/**
 * Fake of the STM32 HAL header for PC tests: just enough for a4988.cpp and irq_lock.h.
 * A GPIO port is an output latch (ODR) that BSRR writes set and reset, as on the chip.
 */
#ifndef FAKE_STM32F1XX_HAL_H
#define FAKE_STM32F1XX_HAL_H

#include <stdint.h>

struct GPIO_TypeDef
{
	uint32_t ODR = 0;

	struct Bsrr
	{
		GPIO_TypeDef *port;
		Bsrr &operator=(uint32_t value)
		{
			port->ODR |= value & 0xFFFFu;   // low half: set
			port->ODR &= ~(value >> 16);    // high half: reset
			return *this;
		}
	} BSRR{this};
};

/* Interrupts don't exist on the PC: the lock does nothing. */
inline uint32_t __get_PRIMASK() { return 0; }
inline void __disable_irq() {}
inline void __set_PRIMASK(uint32_t) {}

#endif /* FAKE_STM32F1XX_HAL_H */
