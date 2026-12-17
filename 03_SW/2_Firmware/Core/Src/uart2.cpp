/**
 * @file    uart2.cpp
 * @brief   USART2 on PA2/PA3, interrupt-driven (see uart2.h).
 */
#include "uart2.h"

namespace
{

Uart2 *s_instance = nullptr;

/* Below the stepper timer (TIM2, priority 0), so UART traffic never delays a step pulse. */
constexpr uint32_t IRQ_PRIORITY = 2;

} // namespace

void Uart2::init(uint32_t baudrate)
{
	s_instance = this;

	__HAL_RCC_GPIOA_CLK_ENABLE();
	__HAL_RCC_USART2_CLK_ENABLE();

	GPIO_InitTypeDef gpio = {};
	gpio.Pin = GPIO_PIN_2;                  // TX
	gpio.Mode = GPIO_MODE_AF_PP;
	gpio.Speed = GPIO_SPEED_FREQ_HIGH;
	HAL_GPIO_Init(GPIOA, &gpio);

	gpio.Pin = GPIO_PIN_3;                  // RX; pull-up keeps an unconnected line idle
	gpio.Mode = GPIO_MODE_INPUT;
	gpio.Pull = GPIO_PULLUP;
	HAL_GPIO_Init(GPIOA, &gpio);

	USART2->CR1 = 0;
	USART2->CR2 = 0;                        // 1 stop bit
	USART2->CR3 = 0;                        // no flow control
	const uint32_t pclk = HAL_RCC_GetPCLK1Freq();   // 36 MHz
	USART2->BRR = (pclk + baudrate / 2u) / baudrate;  // 16x oversampling, rounded
	USART2->CR1 = USART_CR1_UE | USART_CR1_TE | USART_CR1_RE | USART_CR1_RXNEIE;   // 8N1

	HAL_NVIC_SetPriority(USART2_IRQn, IRQ_PRIORITY, 0);
	HAL_NVIC_EnableIRQ(USART2_IRQn);
}

int Uart2::read()
{
	const uint32_t tail = m_rxTail;
	if (tail == m_rxHead) return -1;
	const uint8_t byte = m_rx[tail & MASK];
	m_rxTail = tail + 1;
	return byte;
}

uint32_t Uart2::writeSpace() const
{
	return BUFFER_SIZE - (m_txHead - m_txTail);
}

void Uart2::write(const uint8_t *data, uint32_t length)
{
	uint32_t head = m_txHead;
	for (uint32_t i = 0; i < length && (head - m_txTail) < BUFFER_SIZE; i++)
	{
		m_tx[head & MASK] = data[i];
		head++;
	}
	m_txHead = head;
	USART2->CR1 |= USART_CR1_TXEIE;         // the interrupt sends the bytes
}

void Uart2::onInterrupt()
{
	const uint32_t sr = USART2->SR;

	/* Reading DR after SR also clears an overrun (ORE). */
	if (sr & (USART_SR_RXNE | USART_SR_ORE))
	{
		const uint8_t byte = static_cast<uint8_t>(USART2->DR);
		const uint32_t head = m_rxHead;
		if (sr & USART_SR_ORE) m_rxOverflows = m_rxOverflows + 1;
		if ((head - m_rxTail) < BUFFER_SIZE)
		{
			m_rx[head & MASK] = byte;
			m_rxHead = head + 1;
		}
		else
		{
			m_rxOverflows = m_rxOverflows + 1;
		}
	}

	if ((USART2->CR1 & USART_CR1_TXEIE) && (sr & USART_SR_TXE))
	{
		const uint32_t tail = m_txTail;
		if (tail != m_txHead)
		{
			USART2->DR = m_tx[tail & MASK];
			m_txTail = tail + 1;
		}
		else
		{
			USART2->CR1 &= ~USART_CR1_TXEIE;   // nothing left to send
		}
	}
}

extern "C" void USART2_IRQHandler(void)
{
	if (s_instance != nullptr)
	{
		s_instance->onInterrupt();
	}
}
