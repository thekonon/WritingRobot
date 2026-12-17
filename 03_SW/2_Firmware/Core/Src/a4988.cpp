/**
 * @file    a4988.cpp
 * @brief   STEP/DIR control of one A4988 stepper driver (see a4988.h).
 */
#include "a4988.h"
#include "irq_lock.h"

namespace
{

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
	  m_forward(invertDirection), m_stepHigh(false), m_remaining(0), m_position(0),
	  m_tracking(false), m_target(0), m_interval(2), m_wait(0)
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
	m_tracking = false;
	m_remaining += steps;
}

void A4988::moveTo(int target)
{
	IrqLock lock;
	m_remaining = 0;   // a target replaces queued steps
	m_target = target;
	m_tracking = true;
}

int A4988::getTarget() const
{
	return m_tracking ? m_target : m_position;
}

void A4988::setStepInterval(uint16_t ticks)
{
	m_interval = (ticks < 2) ? 2 : ticks;
}

int A4988::getSteps() const
{
	return m_position;
}

void A4988::setSteps(int steps)
{
	IrqLock lock;
	m_target = m_target + (steps - m_position);   // keep the target in the same place
	m_position = steps;
}

uint32_t A4988::getRemainingSteps() const
{
	return m_remaining;
}

bool A4988::isBusy() const
{
	return m_remaining != 0 || m_stepHigh || (m_tracking && m_position != m_target);
}

void A4988::stop()
{
	IrqLock lock;
	m_remaining = 0;
	m_tracking = false;
}

void A4988::tick()
{
	if (m_stepHigh)
	{
		/* Second half of the pulse. */
		pinLow(m_stepPort, m_stepPin);
		m_stepHigh = false;
		return;
	}
	if (m_wait != 0)
	{
		m_wait--;   // speed limit: wait out the rest of the step interval
		return;
	}

	if (m_remaining != 0)
	{
		m_remaining = m_remaining - 1;
	}
	else if (m_tracking && m_position != m_target)
	{
		const bool forward = m_target > m_position;
		if (forward != m_forward)
		{
			/* Turn around: set DIR now and step on a later tick, so DIR is stable
			 * well before the STEP edge (A4988 needs 200 ns setup). */
			m_forward = forward;
			writeDirPin(forward);
			return;
		}
	}
	else
	{
		return;   // nothing to do
	}

	/* The A4988 steps on the rising edge; count it here. */
	pinHigh(m_stepPort, m_stepPin);
	m_stepHigh = true;
	m_position = m_forward ? m_position + 1 : m_position - 1;
	m_wait = static_cast<uint16_t>(m_interval - 2);   // this tick (high) + the next (low) are 2
}

void A4988::beginStep()
{
	pinHigh(m_stepPort, m_stepPin);
	m_position = m_forward ? m_position + 1 : m_position - 1;
}

void A4988::endStep()
{
	pinLow(m_stepPort, m_stepPin);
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
