/**
 * @file    robot_comm.h
 * @brief   Transport-independent handling of the MotorCAN.csv messages.
 *
 * Every link (CAN, UART, RTT) hands its received messages to handleMessage() and
 * asks nextReply() for the Config_* answers to send back. Received commands end up
 * in one place, so the motion code does not care which link they came from:
 *
 *   can_protocol::SetMotors target;
 *   if (robot_comm::takeSetMotors(target)) { ... }
 *
 * handleMessage() may be called from interrupts (CAN RX) and from the main loop.
 */
#ifndef ROBOT_COMM_H
#define ROBOT_COMM_H

#include <stdint.h>
#include "can_protocol.h"

namespace robot_comm
{

/* Values reported in Config_firmware. */
constexpr uint8_t FIRMWARE_VERSION_MAJOR = 0;
constexpr uint8_t FIRMWARE_VERSION_MINOR = 1;

/* Reply flags, one per Config_* message. Each link keeps its own mask of pending replies. */
enum ReplyFlag : uint8_t
{
	REPLY_STEPS    = 1u << 0,   ///< Config_steps
	REPLY_CUR_STEP = 1u << 1,   ///< Config_cur_step
	REPLY_LENGTHS  = 1u << 2,   ///< Config_lengths
	REPLY_FIRMWARE = 1u << 3,   ///< Config_firmware
};

/**
 * Handle one received message (any ID; unknown IDs are ignored).
 * @return the ReplyFlag bits the sender asked for (Req_mcu), to be OR-ed into the
 *         link's pending mask. 0 for all other messages.
 */
uint8_t handleMessage(uint16_t id, const uint8_t *data, uint8_t dlc);

/**
 * Take the next reply out of @p pending and encode it.
 * @return false if @p pending is empty.
 */
bool nextReply(uint8_t &pending, uint16_t &id, uint8_t data[8], uint8_t &dlc);

/** Fetch the newest Set_motors. Returns false if nothing new arrived since the last call. */
bool takeSetMotors(can_protocol::SetMotors &out);

/** Fetch the newest Set_stepps. Returns false if nothing new arrived since the last call. */
bool takeSetSteps(can_protocol::SetSteps &out);

/* State reported to the app ---------------------------------------------------*/

/** Current step counters, reported in Config_cur_step. */
void setCurrentSteps(uint16_t motor1, uint16_t motor2);

/** Microstepping as log2 of the divisor (4 = 1/16), reported in Config_steps. */
void setMicrostepping(uint8_t motor1Log2, uint8_t motor2Log2);

/** Arm lengths l1..l5 [mm], reported in Config_lengths. */
void setLengths(const uint16_t lengths[can_protocol::NUM_LENGTHS]);

/* Diagnostics -----------------------------------------------------------------*/

/** Count a dropped or malformed frame (used by the links). */
void countError();

/** Malformed messages and frames, plus replies a link failed to queue. */
uint32_t errorCount();

} // namespace robot_comm

#endif /* ROBOT_COMM_H */
