/**
 * @file    stream_frame.cpp
 * @brief   Frame format for the MotorCAN.csv messages over a byte stream (see stream_frame.h).
 */
#include "stream_frame.h"

namespace stream_frame
{

uint8_t crc8(const uint8_t *data, uint32_t length, uint8_t crc)
{
	for (uint32_t i = 0; i < length; i++)
	{
		crc ^= data[i];
		for (uint8_t bit = 0; bit < 8; bit++)
		{
			crc = (crc & 0x80u) ? static_cast<uint8_t>((crc << 1) ^ 0x07u)
			                    : static_cast<uint8_t>(crc << 1);
		}
	}
	return crc;
}

uint8_t encode(uint16_t id, const uint8_t *payload, uint8_t dlc, uint8_t out[MAX_FRAME_SIZE])
{
	if (dlc > MAX_DLC) return 0;

	out[0] = SOF;
	out[1] = static_cast<uint8_t>(id);
	out[2] = static_cast<uint8_t>(id >> 8);
	out[3] = dlc;
	for (uint8_t i = 0; i < dlc; i++)
	{
		out[HEADER_SIZE + i] = payload[i];
	}
	out[HEADER_SIZE + dlc] = crc8(&out[1], 3u + dlc);
	return static_cast<uint8_t>(HEADER_SIZE + dlc + 1);
}

bool Decoder::feed(uint8_t byte)
{
	switch (m_state)
	{
	case State::Sof:
		if (byte == SOF)
		{
			m_crc = 0;
			m_state = State::IdLow;
		}
		break;

	case State::IdLow:
		m_id = byte;
		m_crc = crc8(&byte, 1, m_crc);
		m_state = State::IdHigh;
		break;

	case State::IdHigh:
		m_id = static_cast<uint16_t>(m_id | (byte << 8));
		m_crc = crc8(&byte, 1, m_crc);
		m_state = State::Dlc;
		break;

	case State::Dlc:
		if (byte > MAX_DLC)
		{
			m_errors++;
			m_state = (byte == SOF) ? State::IdLow : State::Sof;
			m_crc = 0;
			break;
		}
		m_dlc = byte;
		m_count = 0;
		m_crc = crc8(&byte, 1, m_crc);
		m_state = (m_dlc == 0) ? State::Crc : State::Payload;
		break;

	case State::Payload:
		m_payload[m_count++] = byte;
		m_crc = crc8(&byte, 1, m_crc);
		if (m_count == m_dlc) m_state = State::Crc;
		break;

	case State::Crc:
		m_state = State::Sof;
		if (byte == m_crc) return true;
		m_errors++;
		break;
	}
	return false;
}

} // namespace stream_frame
