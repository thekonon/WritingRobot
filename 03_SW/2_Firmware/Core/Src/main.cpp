/* USER CODE BEGIN Header */
/**
 ******************************************************************************
 * @file           : main.c
 * @brief          : Main program body
 ******************************************************************************
 * @attention
 *
 * Copyright (c) 2025 STMicroelectronics.
 * All rights reserved.
 *
 * This software is licensed under terms that can be found in the LICENSE file
 * in the root directory of this software component.
 * If no LICENSE file comes with this software, it is provided AS-IS.
 *
 ******************************************************************************
 */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include "can_comm.h"
#include "motion_wrap.h"
#include "robot_comm.h"
#include "rtt.h"
#include "stream_comm.h"
#include "uart2.h"
#include <a4988.h>
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

// Motion settings. Steps are microsteps (1/16), 9600 per arm turn with gear ratio 3.
// Step rate = 10 kHz timer / STEP_INTERVAL_TICKS: 5 -> 2000 steps/s = 75 deg/s at the arm.
// Lower it (min 2) for speed, raise it if the motors stall or skip.
constexpr uint16_t STEP_INTERVAL_TICKS = 5;

// Positive step = arm angle increases (counter-clockwise, as in the ControlApp).
// If a motor turns the wrong way, flip its flag.
constexpr bool MOTOR_LEFT_INVERT = false;
constexpr bool MOTOR_RIGHT_INVERT = false;

// Steps per arm turn = steps/rev x microstepping x gear ratio. Must match config.yaml -> motor
// in the ControlApp (200 x 16 x 3). Used to take the shortest way across 0 (motion_wrap.h).
constexpr int32_t STEPS_PER_ARM_TURN = 200 * 16 * 3;

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/
CAN_HandleTypeDef hcan;

TIM_HandleTypeDef htim1;
TIM_HandleTypeDef htim2;
TIM_HandleTypeDef htim3;

/* USER CODE BEGIN PV */

// Motor 1 = left arm (phi1, Set_motors Motor_1), motor 2 = right arm (phi3, Motor_2)
A4988 motorLeft(STEP_1_GPIO_Port, STEP_1_Pin, DIR_1_GPIO_Port, DIR_1_Pin, MOTOR_LEFT_INVERT);
A4988 motorRight(STEP_2_GPIO_Port, STEP_2_Pin, DIR_2_GPIO_Port, DIR_2_Pin, MOTOR_RIGHT_INVERT);

// Links to the ControlApp that bypass CAN; all of them feed robot_comm
Uart2 uart2;                  // USART2: PA2 = TX, PA3 = RX, 115200 8N1
Rtt rtt;                      // over the ST-Link, see rtt_server.cfg
StreamComm uartLink(uart2);
StreamComm rttLink(rtt);

/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
static void MX_GPIO_Init(void);
static void MX_CAN_Init(void);
static void MX_TIM2_Init(void);
static void MX_TIM1_Init(void);
static void MX_TIM3_Init(void);
static void MX_NVIC_Init(void);
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

/**
 * Apply the newest commands from the ControlApp (any link) to the motors.
 *
 * There is no homing yet, so the firmware does not know where the arms are after power-up.
 * The first Set_motors after a reset therefore only *sets* the position counters: the app
 * sends the pose it shows when you press Connect, and the arms must be in that pose.
 * Every later Set_motors moves the motors to the new targets.
 */
static void applyCommands()
{
	static bool synced = false;

	can_protocol::SetMotors target;
	if (robot_comm::takeSetMotors(target))
	{
		// The app sends angles wrapped to one turn (0 .. STEPS_PER_ARM_TURN-1)
		const int32_t left = static_cast<int32_t>(target.motor1);
		const int32_t right = static_cast<int32_t>(target.motor2);
		if (!synced)
		{
			motorLeft.setSteps(left);
			motorRight.setSteps(right);
			synced = true;
		}
		// Shortest way from where each motor is heading, also across 0 and below it:
		// at 5 steps, a request for 9595 (= -5) moves -10 steps to -5, not +9590.
		motorLeft.moveTo(motion::nearestTarget(motorLeft.getTarget(), left, STEPS_PER_ARM_TURN));
		motorRight.moveTo(motion::nearestTarget(motorRight.getTarget(), right, STEPS_PER_ARM_TURN));
	}

	can_protocol::SetSteps steps;
	if (robot_comm::takeSetSteps(steps))
	{
		motorLeft.setSteps(steps.motor1);   // the CSV defines Set_stepps for motor 1 only
		synced = true;
	}

	// Reported in Config_cur_step as the angle within one turn (0 .. 9599 fits the 14 bits);
	// the counters themselves keep counting below 0 and past a full turn
	robot_comm::setCurrentSteps(
		static_cast<uint16_t>(motion::nearestTarget(STEPS_PER_ARM_TURN / 2 - 1, motorLeft.getSteps(), STEPS_PER_ARM_TURN)),
		static_cast<uint16_t>(motion::nearestTarget(STEPS_PER_ARM_TURN / 2 - 1, motorRight.getSteps(), STEPS_PER_ARM_TURN)));
}

/**
 * Status LED (PC13): shows whether the PC talks to the board.
 * One pattern repeats every second, in 10 slots of 100 ms (bit 9 = first slot, 1 = LED on):
 *
 *   slow blink     ▇▇▇▇▇_____   nothing received: firmware runs, no PC link
 *   double flash   ▇_▇_______   UART link: valid frames within the last LINK_TIMEOUT_MS
 *   triple flash   ▇_▇_▇_____   RTT link (ST-Link)
 *
 * The ControlApp sends a keep-alive every 0.5 s while connected, so the pattern
 * also holds while the pen is not moving. A bad frame (wrong CRC) does not count.
 */
static void updateStatusLed()
{
	constexpr uint32_t LINK_TIMEOUT_MS = 1500;
	constexpr uint16_t PATTERN_IDLE = 0b1111100000;
	constexpr uint16_t PATTERN_UART = 0b1010000000;
	constexpr uint16_t PATTERN_RTT  = 0b1010100000;

	static uint32_t uartFrames = 0, rttFrames = 0;
	static uint32_t uartSeen = 0, rttSeen = 0;
	static bool uartEver = false, rttEver = false;
	const uint32_t now = HAL_GetTick();

	if (uartLink.framesReceived() != uartFrames)
	{
		uartFrames = uartLink.framesReceived();
		uartSeen = now;
		uartEver = true;
	}
	if (rttLink.framesReceived() != rttFrames)
	{
		rttFrames = rttLink.framesReceived();
		rttSeen = now;
		rttEver = true;
	}

	uint16_t pattern = PATTERN_IDLE;
	if (uartEver && now - uartSeen < LINK_TIMEOUT_MS) pattern = PATTERN_UART;
	else if (rttEver && now - rttSeen < LINK_TIMEOUT_MS) pattern = PATTERN_RTT;

	const uint32_t slot = (now / 100u) % 10u;
	const bool on = (pattern >> (9u - slot)) & 1u;
	// The Blue Pill LED lights when PC13 is low
	HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, on ? GPIO_PIN_RESET : GPIO_PIN_SET);
}

void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
	if (htim->Instance == TIM2)
	{
		motorLeft.tick();
		motorRight.tick();
	}
}

void update_timer_period_us(uint32_t microseconds)
{
	uint32_t ticks = microseconds - 1; // at 1 MHz base
	__HAL_TIM_DISABLE(&htim2);         // optional: stop timer briefly
	__HAL_TIM_SET_AUTORELOAD(&htim2, ticks);
	__HAL_TIM_SET_COUNTER(&htim2, 0);  // reset counter if you want a clean start
	__HAL_TIM_ENABLE(&htim2);          // restart
}

/* USER CODE END 0 */

/**
 * @brief  The application entry point.
 * @retval int
 */
int main(void)
{

	/* USER CODE BEGIN 1 */

	/* USER CODE END 1 */

	/* MCU Configuration--------------------------------------------------------*/

	/* Reset of all peripherals, Initializes the Flash interface and the Systick. */
	HAL_Init();

	/* USER CODE BEGIN Init */
	rtt.init();   // early, so OpenOCD finds the RTT block right after reset
	/* USER CODE END Init */

	/* Configure the system clock */
	SystemClock_Config();

	/* USER CODE BEGIN SysInit */

	/* USER CODE END SysInit */

	/* Initialize all configured peripherals */
	MX_GPIO_Init();
	MX_CAN_Init();
	MX_TIM2_Init();
	MX_TIM1_Init();
	MX_TIM3_Init();

	/* Initialize interrupts */
	MX_NVIC_Init();
	/* USER CODE BEGIN 2 */
	// CAN link to the ControlApp. Fails without a connected bus; the rest keeps running.
	can_comm::init(&hcan);
	uart2.init();

	motorLeft.setStepInterval(STEP_INTERVAL_TICKS);
	motorRight.setStepInterval(STEP_INTERVAL_TICKS);

	// Enable interrupts
	HAL_TIM_Base_Start_IT(&htim2);

	// Enable stepper motors
	HAL_GPIO_WritePin(ENABLE_STEPPERS_GPIO_Port, ENABLE_STEPPERS_Pin, GPIO_PIN_RESET);
	HAL_GPIO_WritePin(SLEEP_STEPPERS_GPIO_Port, SLEEP_STEPPERS_Pin, GPIO_PIN_SET);
	HAL_GPIO_WritePin(RESET_STEPPERS_GPIO_Port, RESET_STEPPERS_Pin, GPIO_PIN_SET);

	HAL_GPIO_WritePin(DIR_1_GPIO_Port, DIR_1_Pin, GPIO_PIN_RESET);
	HAL_GPIO_WritePin(DIR_2_GPIO_Port, DIR_2_Pin, GPIO_PIN_RESET);
	HAL_GPIO_WritePin(STEP_1_GPIO_Port, STEP_1_Pin, GPIO_PIN_RESET);
	HAL_GPIO_WritePin(STEP_2_GPIO_Port, STEP_2_Pin, GPIO_PIN_RESET);

	TCurve curve;

	curve.setAcceleration(50.0f);
	curve.setDeltaPhi(10.0f);
	curve.setMaxVelocity(25.0f);

	if(curve.recalculateInternalVariables() != TCurveError::OK) Error_Handler();

	float t_max = curve.getTMax();

	

	/* USER CODE END 2 */

	/* Infinite loop */
	/* USER CODE BEGIN WHILE */
	uint32_t new_period = 200 - 1;   // 200 µs
	while (1)
	{
		/* USER CODE END WHILE */

		/* USER CODE BEGIN 3 */
		can_comm::process();
		uartLink.process();
		rttLink.process();
		applyCommands();
		updateStatusLed();   // blink pattern = which PC link is active
	}
	/* USER CODE END 3 */
}

/**
 * @brief System Clock Configuration
 * @retval None
 */
void SystemClock_Config(void)
{
	RCC_OscInitTypeDef RCC_OscInitStruct = {0};
	RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

	/** Initializes the RCC Oscillators according to the specified parameters
	 * in the RCC_OscInitTypeDef structure.
	 */
	RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
	RCC_OscInitStruct.HSEState = RCC_HSE_ON;
	RCC_OscInitStruct.HSEPredivValue = RCC_HSE_PREDIV_DIV1;
	RCC_OscInitStruct.HSIState = RCC_HSI_ON;
	RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
	RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
	RCC_OscInitStruct.PLL.PLLMUL = RCC_PLL_MUL9;
	if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
	{
		Error_Handler();
	}

	/** Initializes the CPU, AHB and APB buses clocks
	 */
	RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
			|RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
	RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
	RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
	RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV2;
	RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

	if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_2) != HAL_OK)
	{
		Error_Handler();
	}
}

/**
 * @brief NVIC Configuration.
 * @retval None
 */
static void MX_NVIC_Init(void)
{
	/* TIM2_IRQn interrupt configuration */
	HAL_NVIC_SetPriority(TIM2_IRQn, 0, 0);
	HAL_NVIC_EnableIRQ(TIM2_IRQn);
}

/**
 * @brief CAN Initialization Function
 * @param None
 * @retval None
 */
static void MX_CAN_Init(void)
{

	/* USER CODE BEGIN CAN_Init 0 */

	/* USER CODE END CAN_Init 0 */

	/* USER CODE BEGIN CAN_Init 1 */

	/* USER CODE END CAN_Init 1 */
	hcan.Instance = CAN1;
	hcan.Init.Prescaler = 16;
	hcan.Init.Mode = CAN_MODE_NORMAL;
	hcan.Init.SyncJumpWidth = CAN_SJW_1TQ;
	hcan.Init.TimeSeg1 = CAN_BS1_15TQ;
	hcan.Init.TimeSeg2 = CAN_BS2_2TQ;
	hcan.Init.TimeTriggeredMode = DISABLE;
	hcan.Init.AutoBusOff = DISABLE;
	hcan.Init.AutoWakeUp = DISABLE;
	hcan.Init.AutoRetransmission = ENABLE;
	hcan.Init.ReceiveFifoLocked = DISABLE;
	hcan.Init.TransmitFifoPriority = DISABLE;
	if (HAL_CAN_Init(&hcan) != HAL_OK)
	{
		Error_Handler();
	}
	/* USER CODE BEGIN CAN_Init 2 */

	/* USER CODE END CAN_Init 2 */

}

/**
 * @brief TIM1 Initialization Function
 * @param None
 * @retval None
 */
static void MX_TIM1_Init(void)
{

	/* USER CODE BEGIN TIM1_Init 0 */

	/* USER CODE END TIM1_Init 0 */

	TIM_ClockConfigTypeDef sClockSourceConfig = {0};
	TIM_MasterConfigTypeDef sMasterConfig = {0};

	/* USER CODE BEGIN TIM1_Init 1 */

	/* USER CODE END TIM1_Init 1 */
	htim1.Instance = TIM1;
	htim1.Init.Prescaler = 720-1;
	htim1.Init.CounterMode = TIM_COUNTERMODE_UP;
	htim1.Init.Period = 65535;
	htim1.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
	htim1.Init.RepetitionCounter = 0;
	htim1.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
	if (HAL_TIM_Base_Init(&htim1) != HAL_OK)
	{
		Error_Handler();
	}
	sClockSourceConfig.ClockSource = TIM_CLOCKSOURCE_INTERNAL;
	if (HAL_TIM_ConfigClockSource(&htim1, &sClockSourceConfig) != HAL_OK)
	{
		Error_Handler();
	}
	sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
	sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
	if (HAL_TIMEx_MasterConfigSynchronization(&htim1, &sMasterConfig) != HAL_OK)
	{
		Error_Handler();
	}
	/* USER CODE BEGIN TIM1_Init 2 */

	/* USER CODE END TIM1_Init 2 */

}

/**
 * @brief TIM2 Initialization Function
 * @param None
 * @retval None
 */
static void MX_TIM2_Init(void)
{

	/* USER CODE BEGIN TIM2_Init 0 */

	/* USER CODE END TIM2_Init 0 */

	TIM_ClockConfigTypeDef sClockSourceConfig = {0};
	TIM_MasterConfigTypeDef sMasterConfig = {0};

	/* USER CODE BEGIN TIM2_Init 1 */

	/* USER CODE END TIM2_Init 1 */
	htim2.Instance = TIM2;
	htim2.Init.Prescaler = 72-1;
	htim2.Init.CounterMode = TIM_COUNTERMODE_UP;
	htim2.Init.Period = 100-1;
	htim2.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
	htim2.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
	if (HAL_TIM_Base_Init(&htim2) != HAL_OK)
	{
		Error_Handler();
	}
	sClockSourceConfig.ClockSource = TIM_CLOCKSOURCE_INTERNAL;
	if (HAL_TIM_ConfigClockSource(&htim2, &sClockSourceConfig) != HAL_OK)
	{
		Error_Handler();
	}
	sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
	sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
	if (HAL_TIMEx_MasterConfigSynchronization(&htim2, &sMasterConfig) != HAL_OK)
	{
		Error_Handler();
	}
	/* USER CODE BEGIN TIM2_Init 2 */


	/* USER CODE END TIM2_Init 2 */

}

/**
 * @brief TIM3 Initialization Function
 * @param None
 * @retval None
 */
static void MX_TIM3_Init(void)
{

	/* USER CODE BEGIN TIM3_Init 0 */

	/* USER CODE END TIM3_Init 0 */

	TIM_ClockConfigTypeDef sClockSourceConfig = {0};
	TIM_MasterConfigTypeDef sMasterConfig = {0};

	/* USER CODE BEGIN TIM3_Init 1 */

	/* USER CODE END TIM3_Init 1 */
	htim3.Instance = TIM3;
	htim3.Init.Prescaler = 72-1;
	htim3.Init.CounterMode = TIM_COUNTERMODE_UP;
	htim3.Init.Period = 65535;
	htim3.Init.ClockDivision = TIM_CLOCKDIVISION_DIV1;
	htim3.Init.AutoReloadPreload = TIM_AUTORELOAD_PRELOAD_DISABLE;
	if (HAL_TIM_Base_Init(&htim3) != HAL_OK)
	{
		Error_Handler();
	}
	sClockSourceConfig.ClockSource = TIM_CLOCKSOURCE_INTERNAL;
	if (HAL_TIM_ConfigClockSource(&htim3, &sClockSourceConfig) != HAL_OK)
	{
		Error_Handler();
	}
	sMasterConfig.MasterOutputTrigger = TIM_TRGO_RESET;
	sMasterConfig.MasterSlaveMode = TIM_MASTERSLAVEMODE_DISABLE;
	if (HAL_TIMEx_MasterConfigSynchronization(&htim3, &sMasterConfig) != HAL_OK)
	{
		Error_Handler();
	}
	/* USER CODE BEGIN TIM3_Init 2 */

	/* USER CODE END TIM3_Init 2 */

}

/**
 * @brief GPIO Initialization Function
 * @param None
 * @retval None
 */
static void MX_GPIO_Init(void)
{
	GPIO_InitTypeDef GPIO_InitStruct = {0};
	/* USER CODE BEGIN MX_GPIO_Init_1 */

	/* USER CODE END MX_GPIO_Init_1 */

	/* GPIO Ports Clock Enable */
	__HAL_RCC_GPIOC_CLK_ENABLE();
	__HAL_RCC_GPIOD_CLK_ENABLE();
	__HAL_RCC_GPIOA_CLK_ENABLE();
	__HAL_RCC_GPIOB_CLK_ENABLE();

	/*Configure GPIO pin Output Level */
	HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, GPIO_PIN_RESET);

	/*Configure GPIO pin Output Level */
	HAL_GPIO_WritePin(GPIOA, DIR_2_Pin|STEP_2_Pin|ENABLE_STEPPERS_Pin, GPIO_PIN_RESET);

	/*Configure GPIO pin Output Level */
	HAL_GPIO_WritePin(GPIOB, DIR_1_Pin|STEP_1_Pin|SLEEP_STEPPERS_Pin, GPIO_PIN_RESET);

	/*Configure GPIO pin Output Level */
	HAL_GPIO_WritePin(GPIOB, MS3_Pin|MS2_Pin|MS1_Pin|RESET_STEPPERS_Pin, GPIO_PIN_SET);

	/*Configure GPIO pin : LED_Pin */
	GPIO_InitStruct.Pin = LED_Pin;
	GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
	GPIO_InitStruct.Pull = GPIO_NOPULL;
	GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
	HAL_GPIO_Init(LED_GPIO_Port, &GPIO_InitStruct);

	/*Configure GPIO pins : DIR_2_Pin ENABLE_STEPPERS_Pin */
	GPIO_InitStruct.Pin = DIR_2_Pin|ENABLE_STEPPERS_Pin;
	GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
	GPIO_InitStruct.Pull = GPIO_NOPULL;
	GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
	HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);

	/*Configure GPIO pin : STEP_2_Pin */
	GPIO_InitStruct.Pin = STEP_2_Pin;
	GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
	GPIO_InitStruct.Pull = GPIO_NOPULL;
	GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;
	HAL_GPIO_Init(STEP_2_GPIO_Port, &GPIO_InitStruct);

	/*Configure GPIO pins : DIR_1_Pin MS3_Pin MS2_Pin MS1_Pin
                           RESET_STEPPERS_Pin SLEEP_STEPPERS_Pin */
	GPIO_InitStruct.Pin = DIR_1_Pin|MS3_Pin|MS2_Pin|MS1_Pin
			|RESET_STEPPERS_Pin|SLEEP_STEPPERS_Pin;
	GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
	GPIO_InitStruct.Pull = GPIO_NOPULL;
	GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;
	HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

	/*Configure GPIO pin : STEP_1_Pin */
	GPIO_InitStruct.Pin = STEP_1_Pin;
	GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_PP;
	GPIO_InitStruct.Pull = GPIO_NOPULL;
	GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;
	HAL_GPIO_Init(STEP_1_GPIO_Port, &GPIO_InitStruct);

	/* USER CODE BEGIN MX_GPIO_Init_2 */

	/* USER CODE END MX_GPIO_Init_2 */
}

/* USER CODE BEGIN 4 */

/* USER CODE END 4 */

/**
 * @brief  This function is executed in case of error occurrence.
 * @retval None
 */
void Error_Handler(void)
{
	/* USER CODE BEGIN Error_Handler_Debug */
	/* User can add his own implementation to report the HAL error return state */
	__disable_irq();
	while (1)
	{
	}
	/* USER CODE END Error_Handler_Debug */
}
#ifdef USE_FULL_ASSERT
/**
 * @brief  Reports the name of the source file and the source line number
 *         where the assert_param error has occurred.
 * @param  file: pointer to the source file name
 * @param  line: assert_param error line source number
 * @retval None
 */
void assert_failed(uint8_t *file, uint32_t line)
{
	/* USER CODE BEGIN 6 */
	/* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
	/* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
