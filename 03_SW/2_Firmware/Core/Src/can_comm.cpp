/**
 * @file    can_comm.cpp
 * @brief   CAN transport to the ControlApp (see can_comm.h).
 */
#include "can_comm.h"
#include "can_protocol.h"
#include "irq_lock.h"
#include "robot_comm.h"

using namespace can_protocol;

namespace can_comm
{

namespace
{

CAN_HandleTypeDef *s_hcan = nullptr;
volatile bool s_started = false;
volatile uint8_t s_pending = 0;   // robot_comm::ReplyFlag bits

bool sendFrame(uint16_t id, const uint8_t data[8], uint8_t dlc)
{
	CAN_TxHeaderTypeDef header = {};
	header.StdId = id;
	header.IDE = CAN_ID_STD;
	header.RTR = CAN_RTR_DATA;
	header.DLC = dlc;
	header.TransmitGlobalTime = DISABLE;

	uint32_t mailbox;
	return HAL_CAN_AddTxMessage(s_hcan, &header, data, &mailbox) == HAL_OK;
}

/* Send pending replies while TX mailboxes are free. Caller holds the CAN interrupt off. */
void sendPending()
{
	while (s_pending != 0 && HAL_CAN_GetTxMailboxesFreeLevel(s_hcan) > 0)
	{
		uint8_t pending = s_pending;
		uint16_t id;
		uint8_t data[8];
		uint8_t dlc;
		const bool any = robot_comm::nextReply(pending, id, data, dlc);
		s_pending = pending;
		if (!any) break;

		if (!sendFrame(id, data, dlc))
		{
			robot_comm::countError();   // drop it rather than retry forever
		}
	}
}

} // namespace

bool init(CAN_HandleTypeDef *hcan)
{
	s_hcan = hcan;

	/* One filter bank in 16-bit list mode holds four standard IDs (StdId << 5). */
	CAN_FilterTypeDef filter = {};
	filter.FilterBank = 0;
	filter.FilterMode = CAN_FILTERMODE_IDLIST;
	filter.FilterScale = CAN_FILTERSCALE_16BIT;
	filter.FilterIdHigh = static_cast<uint32_t>(ID_SET_MOTORS) << 5;
	filter.FilterIdLow = static_cast<uint32_t>(ID_SET_STEPS) << 5;
	filter.FilterMaskIdHigh = static_cast<uint32_t>(ID_REQ_MCU) << 5;
	filter.FilterMaskIdLow = static_cast<uint32_t>(ID_REQ_MCU) << 5;   // 4th slot unused
	filter.FilterFIFOAssignment = CAN_FILTER_FIFO0;
	filter.FilterActivation = ENABLE;
	filter.SlaveStartFilterBank = 14;   // only relevant on dual-CAN parts

	if (HAL_CAN_ConfigFilter(hcan, &filter) != HAL_OK) return false;
	if (HAL_CAN_Start(hcan) != HAL_OK) return false;
	if (HAL_CAN_ActivateNotification(hcan, CAN_IT_RX_FIFO0_MSG_PENDING) != HAL_OK) return false;

	s_started = true;
	return true;
}

bool isStarted()
{
	return s_started;
}

void process()
{
	if (!s_started) return;
	IrqLock lock;
	sendPending();
}

/* Called from the HAL callback below (CAN RX interrupt). */
void onRxFifo0(CAN_HandleTypeDef *hcan)
{
	CAN_RxHeaderTypeDef header;
	uint8_t data[8] = {0};

	while (HAL_CAN_GetRxFifoFillLevel(hcan, CAN_RX_FIFO0) > 0)
	{
		if (HAL_CAN_GetRxMessage(hcan, CAN_RX_FIFO0, &header, data) != HAL_OK) break;
		if (header.IDE != CAN_ID_STD || header.RTR != CAN_RTR_DATA) continue;
		s_pending |= robot_comm::handleMessage(static_cast<uint16_t>(header.StdId), data,
		                                       static_cast<uint8_t>(header.DLC));
	}
	sendPending();
}

} // namespace can_comm

/* HAL callback (C linkage comes from the HAL header) ---------------------------*/

void HAL_CAN_RxFifo0MsgPendingCallback(CAN_HandleTypeDef *hcan)
{
	can_comm::onRxFifo0(hcan);
}
