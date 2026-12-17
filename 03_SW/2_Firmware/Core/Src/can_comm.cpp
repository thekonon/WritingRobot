/**
 * @file    can_comm.cpp
 * @brief   CAN link to the ControlApp (see can_comm.h).
 */
#include "can_comm.h"

using namespace can_protocol;

namespace can_comm
{

namespace
{

/* Reply flags, one per Config_* message. */
enum : uint8_t
{
	PENDING_STEPS    = 1u << 0,
	PENDING_CUR_STEP = 1u << 1,
	PENDING_LENGTHS  = 1u << 2,
	PENDING_FIRMWARE = 1u << 3,
};

CAN_HandleTypeDef *s_hcan = nullptr;
volatile bool s_started = false;
volatile uint8_t s_pending = 0;
volatile uint32_t s_errors = 0;

/* Commands received in the RX interrupt (newest wins). */
SetMotors s_setMotors = {0, 0};
volatile bool s_hasSetMotors = false;
SetSteps s_setSteps = {0};
volatile bool s_hasSetSteps = false;

/* State reported to the app. Defaults: MS1..MS3 high (1/16), lengths as in config.yaml. */
ConfigSteps s_microstepping = {4, 4};
ConfigCurStep s_curStep = {0, 0};
ConfigLengths s_lengths = {{100, 100, 100, 100, 50}};

/* Short critical section for data shared with the CAN interrupt. */
class IrqLock
{
public:
	IrqLock() : m_primask(__get_PRIMASK()) { __disable_irq(); }
	~IrqLock() { __set_PRIMASK(m_primask); }
	IrqLock(const IrqLock &) = delete;
	IrqLock &operator=(const IrqLock &) = delete;
private:
	uint32_t m_primask;
};

bool sendFrame(uint16_t id, const uint8_t data[8], uint8_t dlc)
{
	CAN_TxHeaderTypeDef header = {};
	header.StdId = id;
	header.IDE = CAN_ID_STD;
	header.RTR = CAN_RTR_DATA;
	header.DLC = dlc;
	header.TransmitGlobalTime = DISABLE;

	uint32_t mailbox;
	return HAL_CAN_AddTxMessage(s_hcan, &header, data, &mailbox) == HAL_OK;
}

/* Send pending replies while TX mailboxes are free. Caller holds the CAN interrupt off. */
void sendPending()
{
	while (s_pending != 0 && HAL_CAN_GetTxMailboxesFreeLevel(s_hcan) > 0)
	{
		uint8_t data[8];
		uint8_t dlc;
		uint16_t id;
		uint8_t flag;

		if (s_pending & PENDING_STEPS)
		{
			flag = PENDING_STEPS;
			id = ID_CONFIG_STEPS;
			dlc = encode(s_microstepping, data);
		}
		else if (s_pending & PENDING_CUR_STEP)
		{
			flag = PENDING_CUR_STEP;
			id = ID_CONFIG_CUR_STEP;
			dlc = encode(s_curStep, data);
		}
		else if (s_pending & PENDING_LENGTHS)
		{
			flag = PENDING_LENGTHS;
			id = ID_CONFIG_LENGTHS;
			dlc = encode(s_lengths, data);
		}
		else
		{
			flag = PENDING_FIRMWARE;
			id = ID_CONFIG_FIRMWARE;
			dlc = encode(ConfigFirmware{FIRMWARE_VERSION_MAJOR, FIRMWARE_VERSION_MINOR}, data);
		}

		if (!sendFrame(id, data, dlc))
		{
			s_errors++;   // drop it rather than retry forever
		}
		s_pending &= static_cast<uint8_t>(~flag);
	}
}

/* Handle one received frame. Runs in the CAN RX interrupt. */
void handleFrame(const CAN_RxHeaderTypeDef &header, const uint8_t data[8])
{
	if (header.IDE != CAN_ID_STD || header.RTR != CAN_RTR_DATA) return;

	const uint8_t dlc = static_cast<uint8_t>(header.DLC);
	bool ok = true;

	switch (header.StdId)
	{
	case ID_SET_MOTORS:
		ok = decode(data, dlc, s_setMotors);
		if (ok) s_hasSetMotors = true;
		break;

	case ID_SET_STEPS:
		ok = decode(data, dlc, s_setSteps);
		if (ok) s_hasSetSteps = true;
		break;

	case ID_REQ_MCU:
	{
		ReqMcu req;
		ok = decode(data, dlc, req);
		if (ok)
		{
			s_pending |= static_cast<uint8_t>((req.microsteps ? PENDING_STEPS : 0) |
			                                  (req.curSteps   ? PENDING_CUR_STEP : 0) |
			                                  (req.lengths    ? PENDING_LENGTHS : 0) |
			                                  (req.firmware   ? PENDING_FIRMWARE : 0));
		}
		break;
	}

	default:
		break;   // the filter only lets the IDs above through
	}

	if (!ok) s_errors++;
}

} // namespace

/* Public API -----------------------------------------------------------------*/

bool init(CAN_HandleTypeDef *hcan)
{
	s_hcan = hcan;

	/* One filter bank in 16-bit list mode holds four standard IDs (StdId << 5). */
	CAN_FilterTypeDef filter = {};
	filter.FilterBank = 0;
	filter.FilterMode = CAN_FILTERMODE_IDLIST;
	filter.FilterScale = CAN_FILTERSCALE_16BIT;
	filter.FilterIdHigh = static_cast<uint32_t>(ID_SET_MOTORS) << 5;
	filter.FilterIdLow = static_cast<uint32_t>(ID_SET_STEPS) << 5;
	filter.FilterMaskIdHigh = static_cast<uint32_t>(ID_REQ_MCU) << 5;
	filter.FilterMaskIdLow = static_cast<uint32_t>(ID_REQ_MCU) << 5;   // 4th slot unused
	filter.FilterFIFOAssignment = CAN_FILTER_FIFO0;
	filter.FilterActivation = ENABLE;
	filter.SlaveStartFilterBank = 14;   // only relevant on dual-CAN parts

	if (HAL_CAN_ConfigFilter(hcan, &filter) != HAL_OK) return false;
	if (HAL_CAN_Start(hcan) != HAL_OK) return false;
	if (HAL_CAN_ActivateNotification(hcan, CAN_IT_RX_FIFO0_MSG_PENDING) != HAL_OK) return false;

	s_started = true;
	return true;
}

bool isStarted()
{
	return s_started;
}

void process()
{
	if (!s_started) return;
	IrqLock lock;
	sendPending();
}

bool takeSetMotors(SetMotors &out)
{
	IrqLock lock;
	if (!s_hasSetMotors) return false;
	out = s_setMotors;
	s_hasSetMotors = false;
	return true;
}

bool takeSetSteps(SetSteps &out)
{
	IrqLock lock;
	if (!s_hasSetSteps) return false;
	out = s_setSteps;
	s_hasSetSteps = false;
	return true;
}

void setCurrentSteps(uint16_t motor1, uint16_t motor2)
{
	IrqLock lock;
	s_curStep.motor1 = motor1;
	s_curStep.motor2 = motor2;
}

void setMicrostepping(uint8_t motor1Log2, uint8_t motor2Log2)
{
	IrqLock lock;
	s_microstepping.microsteppingM1 = motor1Log2;
	s_microstepping.microsteppingM2 = motor2Log2;
}

void setLengths(const uint16_t lengths[NUM_LENGTHS])
{
	IrqLock lock;
	for (uint8_t i = 0; i < NUM_LENGTHS; i++)
	{
		s_lengths.length[i] = lengths[i];
	}
}

uint32_t errorCount()
{
	return s_errors;
}

} // namespace can_comm

/* HAL callback (C linkage comes from the HAL header) ---------------------------*/

void HAL_CAN_RxFifo0MsgPendingCallback(CAN_HandleTypeDef *hcan)
{
	CAN_RxHeaderTypeDef header;
	uint8_t data[8] = {0};

	while (HAL_CAN_GetRxFifoFillLevel(hcan, CAN_RX_FIFO0) > 0)
	{
		if (HAL_CAN_GetRxMessage(hcan, CAN_RX_FIFO0, &header, data) != HAL_OK) break;
		can_comm::handleFrame(header, data);
	}
	can_comm::sendPending();
}
