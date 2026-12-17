/**
 * @file    can_comm.h
 * @brief   CAN link to the ControlApp: filter, start, RX interrupt and Config_* replies.
 *
 * Usage (main.cpp):
 *   can_comm::init(&hcan);          // after MX_CAN_Init()
 *   can_comm::process();            // regularly from the main loop
 *   if (can_comm::takeSetMotors(t)) // new target from the app
 *
 * Received commands are stored by the RX interrupt (newest wins) and fetched with the
 * take*() functions. Req_mcu replies are sent straight from the interrupt when a TX
 * mailbox is free; anything left over is sent by process().
 */
#ifndef CAN_COMM_H
#define CAN_COMM_H

#include "stm32f1xx_hal.h"
#include "can_protocol.h"

namespace can_comm
{

/* Values reported in Config_firmware. */
constexpr uint8_t FIRMWARE_VERSION_MAJOR = 0;
constexpr uint8_t FIRMWARE_VERSION_MINOR = 1;

/**
 * Configure the RX filter (IDs 10, 15, 50 -> FIFO0), start CAN and enable the
 * FIFO0 message-pending interrupt.
 * @return false if the HAL refused. HAL_CAN_Start fails when the bus is not
 *         connected (no recessive level on CAN_RX); the rest of the firmware keeps running.
 */
bool init(CAN_HandleTypeDef *hcan);

/** True after a successful init(). */
bool isStarted();

/** Send replies that did not fit into the TX mailboxes yet. Call from the main loop. */
void process();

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

/** Received frames too short for their ID, plus replies the HAL refused to queue. */
uint32_t errorCount();

} // namespace can_comm

#endif /* CAN_COMM_H */
