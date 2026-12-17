/**
 * @file    stream_frame.h
 * @brief   Carries the MotorCAN.csv messages over a byte stream (UART, RTT).
 *
 * The payloads are exactly the CAN payloads (see can_protocol.h); a frame only adds
 * what CAN gives for free: a start marker, the ID, the length and a checksum.
 *
 *   byte 0      0xA5                 start of frame
 *   byte 1..2   ID, little-endian    the CAN ID (e.g. 10 = Set_motors)
 *   byte 3      DLC                  0..8
 *   byte 4..    payload              DLC bytes
 *   last        CRC-8                poly 0x07, init 0x00, over bytes 1 .. 3+DLC
 *
 * Mirrored in 03_SW/1_ControlApp/src/communication/stream_protocol.py.
 */
#ifndef STREAM_FRAME_H
#define STREAM_FRAME_H

#include <stdint.h>

namespace stream_frame
{

constexpr uint8_t SOF = 0xA5;
constexpr uint8_t MAX_DLC = 8;
constexpr uint8_t HEADER_SIZE = 4;                          ///< SOF, ID lo, ID hi, DLC
constexpr uint8_t MAX_FRAME_SIZE = HEADER_SIZE + MAX_DLC + 1;   ///< 13

/** CRC-8, polynomial 0x07, initial value 0, no reflection. */
uint8_t crc8(const uint8_t *data, uint32_t length, uint8_t crc = 0);

/**
 * Build a frame into @p out (at least MAX_FRAME_SIZE bytes).
 * @return the frame length, or 0 if @p dlc > 8.
 */
uint8_t encode(uint16_t id, const uint8_t *payload, uint8_t dlc, uint8_t out[MAX_FRAME_SIZE]);

/** Byte-by-byte frame parser. Resynchronises on the next SOF after a bad frame. */
class Decoder
{
public:
	/**
	 * Feed one received byte.
	 * @return true when a complete, valid frame is available in id()/dlc()/payload().
	 */
	bool feed(uint8_t byte);

	uint16_t id() const { return m_id; }
	uint8_t dlc() const { return m_dlc; }
	const uint8_t *payload() const { return m_payload; }

	/** Frames dropped for a bad length or checksum. */
	uint32_t errors() const { return m_errors; }

private:
	enum class State : uint8_t { Sof, IdLow, IdHigh, Dlc, Payload, Crc };

	State m_state = State::Sof;
	uint16_t m_id = 0;
	uint8_t m_dlc = 0;
	uint8_t m_count = 0;
	uint8_t m_crc = 0;
	uint8_t m_payload[MAX_DLC] = {0};
	uint32_t m_errors = 0;
};

} // namespace stream_frame

#endif /* STREAM_FRAME_H */
