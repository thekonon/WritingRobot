/**
 * @file    uart2.h
 * @brief   USART2 on PA2 (TX) / PA3 (RX), interrupt-driven, as a ByteStream.
 *
 * Wiring: a 3.3 V USB-UART adapter (CP2102, CH340, FTDI ...):
 *   adapter RX  <- PA2 (Blue Pill "A2")
 *   adapter TX  -> PA3 (Blue Pill "A3")
 *   adapter GND -- GND
 * Leave the adapter's 5 V/3.3 V pin unconnected while the board has its own supply.
 *
 * USART2 is set up here directly on the registers, because the HAL UART driver is not
 * part of this project. If you later enable USART2 in CubeMX, delete this file and its
 * USART2_IRQHandler, or the two will clash.
 */
#ifndef UART2_H
#define UART2_H

#include "stm32f1xx_hal.h"
#include "stream_comm.h"

class Uart2 : public ByteStream
{
public:
	static constexpr uint32_t DEFAULT_BAUDRATE = 115200;

	/** Configure PA2/PA3 and USART2 (8N1) and enable its interrupt. Call after SystemClock_Config(). */
	void init(uint32_t baudrate = DEFAULT_BAUDRATE);

	int read() override;
	uint32_t writeSpace() const override;
	void write(const uint8_t *data, uint32_t length) override;

	/** Bytes lost because the RX buffer was full or the hardware overran. */
	uint32_t rxOverflows() const { return m_rxOverflows; }

	/** Called from USART2_IRQHandler. */
	void onInterrupt();

private:
	static constexpr uint32_t BUFFER_SIZE = 256;   // power of two
	static constexpr uint32_t MASK = BUFFER_SIZE - 1;

	uint8_t m_rx[BUFFER_SIZE] = {0};
	volatile uint32_t m_rxHead = 0;   // written by the interrupt
	volatile uint32_t m_rxTail = 0;   // written by read()

	uint8_t m_tx[BUFFER_SIZE] = {0};
	volatile uint32_t m_txHead = 0;   // written by write()
	volatile uint32_t m_txTail = 0;   // written by the interrupt

	volatile uint32_t m_rxOverflows = 0;
};

#endif /* UART2_H */
