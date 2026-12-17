/**
 * @file    rtt.h
 * @brief   Minimal SEGGER-compatible RTT channel 0 as a ByteStream: talk to the PC over
 *          the ST-Link (SWDIO/SWCLK), no extra wires.
 *
 * RTT is a pair of ring buffers in RAM, found by the debugger through the ID string
 * "SEGGER RTT". OpenOCD reads/writes them while the MCU runs and serves channel 0 on a
 * TCP port, which the ControlApp connects to (see rtt_server.cfg in the firmware folder):
 *
 *   openocd -f openocd.cfg -f rtt_server.cfg      -> TCP 127.0.0.1:9090
 *
 * Only one program can use the ST-Link at a time: stop the debugger first, or use the
 * debugger's own RTT support instead.
 */
#ifndef RTT_H
#define RTT_H

#include <stdint.h>
#include "stream_comm.h"

class Rtt : public ByteStream
{
public:
	/** Set up the control block. Call early in main(), before OpenOCD's "rtt start". */
	void init();

	int read() override;
	uint32_t writeSpace() const override;
	void write(const uint8_t *data, uint32_t length) override;
};

#endif /* RTT_H */
