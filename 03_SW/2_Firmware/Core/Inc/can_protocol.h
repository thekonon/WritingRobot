/**
 * @file    can_protocol.h
 * @brief   Encode/decode of the Writing Robot CAN messages.
 *
 * Mirrors 03_SW/1_ControlApp/src/datamatrix/MotorCAN.csv (the single source of truth).
 * If the CSV changes, update the IDs, bit positions and limits here.
 *
 * Bit layout: Intel / little-endian. "Start bit" n is bit (n % 8) of data byte (n / 8),
 * so a signal's bytes are least significant first. The CSV does not define the byte
 * order yet; this is the assumption shared with the ControlApp (P-05).
 *
 * This module has no HAL dependency, so it can be unit-tested on a PC.
 */
#ifndef CAN_PROTOCOL_H
#define CAN_PROTOCOL_H

#include <stdint.h>

namespace can_protocol
{

/* Message IDs (standard 11-bit, decimal as in the CSV) ----------------------*/
constexpr uint16_t ID_SET_MOTORS       = 10;   ///< App -> MCU
constexpr uint16_t ID_SET_STEPS        = 15;   ///< App -> MCU ("Set_stepps" in the CSV)
constexpr uint16_t ID_SET_MOTION       = 20;   ///< App -> MCU
constexpr uint16_t ID_REQ_MCU          = 50;   ///< App -> MCU
constexpr uint16_t ID_CONFIG_STEPS     = 100;  ///< MCU -> App
constexpr uint16_t ID_CONFIG_CUR_STEP  = 101;  ///< MCU -> App
constexpr uint16_t ID_CONFIG_LENGTHS   = 102;  ///< MCU -> App
constexpr uint16_t ID_CONFIG_FIRMWARE  = 103;  ///< MCU -> App
constexpr uint16_t ID_STATUS_QUEUE     = 104;  ///< MCU -> App
constexpr uint16_t ID_CONFIG_MOTION    = 105;  ///< MCU -> App

/* Signal limits ("Value Range" column = maximum value) ----------------------*/
constexpr uint8_t  MICROSTEPPING_MAX = 4;       ///< log2 of the divisor, 4 = 1/16
constexpr uint16_t CUR_STEP_MAX      = 16383;   ///< 14 bits
constexpr uint16_t LENGTH_MAX        = 4095;    ///< 12 bits [mm]
constexpr uint8_t  NUM_LENGTHS       = 5;       ///< l1..l5
constexpr uint16_t MAX_VELOCITY_MAX  = 65535;   ///< 16 bits [steps/s]
constexpr uint32_t ACCELERATION_MAX  = 16777215;   ///< 24 bits [steps/s^2]

/* Messages App -> MCU -------------------------------------------------------*/

/** Set_motors (ID 10): target step of each motor (absolute by default). */
struct SetMotors
{
	uint32_t motor1;   ///< Motor_1, 32 bits @ 0
	uint32_t motor2;   ///< Motor_2, 32 bits @ 32
};

/** Set_stepps (ID 15): set the current step counter without moving. */
struct SetSteps
{
	uint16_t motor1;   ///< Motor_1, 14 bits @ 0
};

/** Set_motion (ID 20): motion limits of both motors, changeable at runtime. */
struct SetMotion
{
	uint16_t maxVelocity;    ///< Max_velocity, 16 bits @ 0 [steps/s]
	uint32_t acceleration;   ///< Acceleration, 24 bits @ 16 [steps/s^2]
};

/** Req_mcu (ID 50): ask the MCU to broadcast Config_* messages. */
struct ReqMcu
{
	bool microsteps;   ///< bit 0 -> Config_steps
	bool curSteps;     ///< bit 1 -> Config_cur_step
	bool lengths;      ///< bit 2 -> Config_lengths
	bool firmware;     ///< bit 3 -> Config_firmware
	bool queue;        ///< bit 4 -> Status_queue
	bool motion;       ///< bit 5 -> Config_motion
};

/* Messages MCU -> App -------------------------------------------------------*/

/** Config_steps (ID 100): A4988 microstepping as log2 of the divisor. */
struct ConfigSteps
{
	uint8_t microsteppingM1;   ///< 3 bits @ 0, 0..4
	uint8_t microsteppingM2;   ///< 3 bits @ 3, 0..4
};

/** Config_cur_step (ID 101): current step counters. */
struct ConfigCurStep
{
	uint16_t motor1;   ///< 14 bits @ 0
	uint16_t motor2;   ///< 14 bits @ 14
};

/** Config_lengths (ID 102): arm lengths l1..l5 [mm]. */
struct ConfigLengths
{
	uint16_t length[NUM_LENGTHS];   ///< 12 bits each @ 0, 12, 24, 36, 48
};

/** Config_firmware (ID 103): firmware version. */
struct ConfigFirmware
{
	uint8_t major;   ///< 8 bits @ 0
	uint8_t minor;   ///< 8 bits @ 8
};

/** Status_queue (ID 104): room in the motion queue, for the app's flow control.
 *  The app may send (freeSlots - (sent - received)) more Set_motors right now. */
struct StatusQueue
{
	uint8_t freeSlots;    ///< 8 bits @ 0: Set_motors the MCU can take now
	uint8_t queueSize;    ///< 8 bits @ 8: capacity of the queue
	uint16_t received;    ///< 16 bits @ 16: Set_motors received since reset, mod 65536
	bool moving;          ///< 1 bit @ 32: the motors are running
};

/** Config_motion (ID 105): the motion limits in effect. */
struct ConfigMotion
{
	uint16_t maxVelocity;    ///< 16 bits @ 0 [steps/s]
	uint32_t acceleration;   ///< 24 bits @ 16 [steps/s^2]
	bool pending;            ///< 1 bit @ 40: a Set_motion waits for the motors to stop
};

/* Generic signal access (Intel byte order) ----------------------------------*/

/** Read @p length bits starting at bit @p startBit of an 8-byte payload. */
uint64_t getSignal(const uint8_t data[8], uint8_t startBit, uint8_t length);

/** Write the low @p length bits of @p value at bit @p startBit of an 8-byte payload. */
void setSignal(uint8_t data[8], uint8_t startBit, uint8_t length, uint64_t value);

/* Decoders: return false if the frame is shorter than the message needs ------*/
bool decode(const uint8_t *data, uint8_t dlc, SetMotors &out);
bool decode(const uint8_t *data, uint8_t dlc, SetSteps &out);
bool decode(const uint8_t *data, uint8_t dlc, ReqMcu &out);
bool decode(const uint8_t *data, uint8_t dlc, SetMotion &out);

/* Encoders: fill data[8] (zeroed first), clamp values to the CSV maximum,
 * and return the DLC (number of bytes to send). ----------------------------*/
uint8_t encode(const ConfigSteps &msg, uint8_t data[8]);
uint8_t encode(const ConfigCurStep &msg, uint8_t data[8]);
uint8_t encode(const ConfigLengths &msg, uint8_t data[8]);
uint8_t encode(const ConfigFirmware &msg, uint8_t data[8]);
uint8_t encode(const StatusQueue &msg, uint8_t data[8]);
uint8_t encode(const ConfigMotion &msg, uint8_t data[8]);

} // namespace can_protocol

#endif /* CAN_PROTOCOL_H */
