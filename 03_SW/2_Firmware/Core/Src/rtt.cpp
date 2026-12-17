/**
 * @file    rtt.cpp
 * @brief   Minimal SEGGER-compatible RTT channel 0 (see rtt.h).
 *
 * The control block layout must match SEGGER_RTT.h, because the debugger (OpenOCD,
 * J-Link) parses it from RAM. Each buffer is a ring with one slot always free:
 * empty when WrOff == RdOff, full when WrOff + 1 == RdOff (modulo the size).
 *   up   (MCU -> PC): the MCU writes WrOff, the debugger writes RdOff.
 *   down (PC -> MCU): the debugger writes WrOff, the MCU writes RdOff.
 */
#include "rtt.h"

#include <stddef.h>

namespace
{

constexpr uint32_t UP_SIZE = 256;
constexpr uint32_t DOWN_SIZE = 128;
constexpr uint32_t MODE_NO_BLOCK_SKIP = 0;

struct RttBuffer
{
	const char *name;
	uint8_t *buffer;
	uint32_t size;
	volatile uint32_t wrOff;
	volatile uint32_t rdOff;
	uint32_t flags;
};

struct RttControlBlock
{
	char id[16];
	int32_t maxUpBuffers;
	int32_t maxDownBuffers;
	RttBuffer up[1];
	RttBuffer down[1];
};

static_assert(offsetof(RttControlBlock, up) == 24, "RTT control block layout");
static_assert(sizeof(RttBuffer) == 24, "RTT buffer layout");

uint8_t s_upBuffer[UP_SIZE];
uint8_t s_downBuffer[DOWN_SIZE];

/* volatile: the debugger reads and writes it behind the compiler's back. */
volatile RttControlBlock s_rtt;

} // namespace

void Rtt::init()
{
	s_rtt.maxUpBuffers = 1;
	s_rtt.maxDownBuffers = 1;

	s_rtt.up[0].name = "Terminal";
	s_rtt.up[0].buffer = s_upBuffer;
	s_rtt.up[0].size = UP_SIZE;
	s_rtt.up[0].wrOff = 0;
	s_rtt.up[0].rdOff = 0;
	s_rtt.up[0].flags = MODE_NO_BLOCK_SKIP;

	s_rtt.down[0].name = "Terminal";
	s_rtt.down[0].buffer = s_downBuffer;
	s_rtt.down[0].size = DOWN_SIZE;
	s_rtt.down[0].wrOff = 0;
	s_rtt.down[0].rdOff = 0;
	s_rtt.down[0].flags = MODE_NO_BLOCK_SKIP;

	/* Write the ID last, so the debugger never finds a half-initialised block. */
	static const char ID[] = "SEGGER RTT";
	for (uint32_t i = 0; i < sizeof(s_rtt.id); i++)
	{
		s_rtt.id[i] = (i < sizeof(ID)) ? ID[i] : '\0';
	}
	__asm volatile("dmb" ::: "memory");
}

int Rtt::read()
{
	volatile RttBuffer &down = s_rtt.down[0];
	const uint32_t rd = down.rdOff;
	if (rd == down.wrOff) return -1;

	const uint8_t byte = s_downBuffer[rd];
	down.rdOff = (rd + 1 == DOWN_SIZE) ? 0 : rd + 1;
	return byte;
}

uint32_t Rtt::writeSpace() const
{
	const volatile RttBuffer &up = s_rtt.up[0];
	const uint32_t wr = up.wrOff;
	const uint32_t rd = up.rdOff;
	return (rd > wr) ? (rd - wr - 1) : (UP_SIZE - (wr - rd) - 1);
}

void Rtt::write(const uint8_t *data, uint32_t length)
{
	volatile RttBuffer &up = s_rtt.up[0];
	uint32_t wr = up.wrOff;
	for (uint32_t i = 0; i < length; i++)
	{
		const uint32_t next = (wr + 1 == UP_SIZE) ? 0 : wr + 1;
		if (next == up.rdOff) break;   // full: drop the rest (StreamComm checks space first)
		s_upBuffer[wr] = data[i];
		wr = next;
	}
	__asm volatile("dmb" ::: "memory");   // data before the offset that publishes it
	up.wrOff = wr;
}
