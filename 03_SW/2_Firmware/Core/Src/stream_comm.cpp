/**
 * @file    stream_comm.cpp
 * @brief   Link to the ControlApp over a byte stream (see stream_comm.h).
 */
#include "stream_comm.h"
#include "robot_comm.h"

/* Bounds the time spent per call, so a flood of bytes can't starve the main loop. */
static constexpr uint32_t MAX_BYTES_PER_PROCESS = 256;

void StreamComm::process()
{
	for (uint32_t i = 0; i < MAX_BYTES_PER_PROCESS; i++)
	{
		const int byte = m_stream.read();
		if (byte < 0) break;
		if (m_decoder.feed(static_cast<uint8_t>(byte)))
		{
			m_frames++;
			m_pending |= robot_comm::handleMessage(m_decoder.id(), m_decoder.payload(), m_decoder.dlc());
		}
	}

	/* Replies wait here until the transport has room for a whole frame. */
	while (m_pending != 0 && m_stream.writeSpace() >= stream_frame::MAX_FRAME_SIZE)
	{
		uint16_t id;
		uint8_t data[8];
		uint8_t dlc;
		if (!robot_comm::nextReply(m_pending, id, data, dlc)) break;

		uint8_t frame[stream_frame::MAX_FRAME_SIZE];
		const uint8_t length = stream_frame::encode(id, data, dlc, frame);
		m_stream.write(frame, length);
	}
}
