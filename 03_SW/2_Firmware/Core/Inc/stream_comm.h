/**
 * @file    stream_comm.h
 * @brief   Link to the ControlApp over any byte stream (UART, RTT), bypassing CAN.
 *
 * Decodes stream_frame frames, hands the messages to robot_comm and sends the
 * Config_* replies back over the same stream. Create one per transport:
 *
 *   Uart2 uart;                 // or Rtt rtt;
 *   StreamComm uartLink(uart);
 *   uart.init();
 *   ...
 *   uartLink.process();         // regularly from the main loop
 */
#ifndef STREAM_COMM_H
#define STREAM_COMM_H

#include <stdint.h>
#include "stream_frame.h"

/** A transport the stream link can read from and write to. Must not block. */
class ByteStream
{
public:
	/** Next received byte (0..255), or -1 if none is waiting. */
	virtual int read() = 0;

	/** Free space in the transmit buffer [bytes]. */
	virtual uint32_t writeSpace() const = 0;

	/** Queue @p length bytes; only called when writeSpace() >= length. */
	virtual void write(const uint8_t *data, uint32_t length) = 0;

protected:
	~ByteStream() = default;
};

class StreamComm
{
public:
	explicit StreamComm(ByteStream &stream) : m_stream(stream) {}

	/** Read and handle everything received, then send pending replies. Call from the main loop. */
	void process();

	/** Valid frames received so far. */
	uint32_t framesReceived() const { return m_frames; }

	/** Frames dropped for a bad length or checksum. */
	uint32_t frameErrors() const { return m_decoder.errors(); }

private:
	ByteStream &m_stream;
	stream_frame::Decoder m_decoder;
	uint8_t m_pending = 0;   // robot_comm::ReplyFlag bits
	uint32_t m_frames = 0;
};

#endif /* STREAM_COMM_H */
