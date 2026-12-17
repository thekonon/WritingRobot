/**
 * @file    can_comm.h
 * @brief   CAN transport to the ControlApp: filter, start, RX interrupt, Config_* replies.
 *
 * Usage (main.cpp):
 *   can_comm::init(&hcan);   // after MX_CAN_Init()
 *   can_comm::process();     // regularly from the main loop
 *
 * Received messages go to robot_comm (fetch commands with robot_comm::takeSetMotors()).
 * Req_mcu replies are sent straight from the interrupt when a TX mailbox is free;
 * anything left over is sent by process().
 */
#ifndef CAN_COMM_H
#define CAN_COMM_H

#include "stm32f1xx_hal.h"

namespace can_comm
{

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

} // namespace can_comm

#endif /* CAN_COMM_H */
