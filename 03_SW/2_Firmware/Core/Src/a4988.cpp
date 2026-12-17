/**
 * @file    a4988.cpp
 * @brief   STEP/DIR control of one A4988 stepper driver (see a4988.h).
 */
#include "a4988.h"

namespace
{

/* Short critical section for counters shared with the timer interrupt. */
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

/* BSRR writes are atomic, so the interrupt and the main loop can share a port. */
inline void pinHigh(GPIO_TypeDef *port, uint16_t pin) { port->BSRR = pin; }
inline void pinLow(GPIO_TypeDef *port, uint16_t pin)  { port->BSRR = static_cast<uint32_t>(pin) << 16u; }

} // namespace

A4988::A4988(GPIO_TypeDef *stepPort, uint16_t stepPin,
             GPIO_TypeDef *dirPort, uint16_t dirPin,
             bool invertDirection)
	: m_stepPort(stepPort), m_stepPin(stepPin),
	  m_dirPort(dirPort), m_dirPin(dirPin),
	  m_invertDirection(invertDirection),
	  m_forward(invertDirection), m_stepHigh(false), m_remaining(0), m_position(0)
{
	/* Only the variables are set here; the pins are configured by MX_GPIO_Init(),
	 * which runs after global objects are constructed. MX_GPIO_Init() drives DIR low,
	 * which is "forward" only for an inverted motor, hence m_forward(invertDirection). */
}

void A4988::setDirection(bool forward)
{
	IrqLock lock;   // pin and counting direction change together
	m_forward = forward;
	writeDirPin(forward);
}

bool A4988::getDirection() const
{
	return m_forward;
}

void A4988::sendSteps(uint32_t steps)
{
	IrqLock lock;
	m_remaining += steps;
}

int A4988::getSteps() const
{
	return m_position;
}

void A4988::setSteps(int steps)
{
	IrqLock lock;
	m_position = steps;
}

uint32_t A4988::getRemainingSteps() const
{
	return m_remaining;
}

bool A4988::isBusy() const
{
	return m_remaining != 0 || m_stepHigh;
}

void A4988::stop()
{
	IrqLock lock;
	m_remaining = 0;
}

void A4988::tick()
{
	if (m_stepHigh)
	{
		/* Second half of the pulse. */
		pinLow(m_stepPort, m_stepPin);
		m_stepHigh = false;
	}
	else if (m_remaining != 0)
	{
		/* The A4988 steps on the rising edge; count it here. */
		pinHigh(m_stepPort, m_stepPin);
		m_stepHigh = true;
		m_remaining = m_remaining - 1;
		m_position = m_forward ? m_position + 1 : m_position - 1;
	}
}

void A4988::writeDirPin(bool forward)
{
	if (forward != m_invertDirection)
	{
		pinHigh(m_dirPort, m_dirPin);
	}
	else
	{
		pinLow(m_dirPort, m_dirPin);
	}
}
