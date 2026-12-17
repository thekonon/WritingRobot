/**
 * @file    irq_lock.h
 * @brief   Scoped critical section: interrupts are off while the object lives.
 *
 * Restores the previous PRIMASK, so it nests and is safe inside interrupts.
 * Keep the protected code short: it delays the stepper timer.
 */
#ifndef IRQ_LOCK_H
#define IRQ_LOCK_H

#include "stm32f1xx_hal.h"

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

#endif /* IRQ_LOCK_H */
