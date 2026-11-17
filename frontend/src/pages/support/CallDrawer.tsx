// One call's details (FR-CS-01/03): rider, booking, stops, vehicle, times, and why it was
// cancelled; staff with customer_center.edit can cancel it while the rider is not on board,
// choosing a reason (and writing a note for "Other").
import {
  App as AntApp,
  Button,
  Descriptions,
  Drawer,
  Flex,
  Form,
  Input,
  Modal,
  Select,
} from "antd";
import { useMemo, useState } from "react";
import { Link } from "react-router";

import { useAllStops, useCallWrites } from "../../api/queries";
import type { Call, CallCancelIn, CancelReason, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { errorText, showFieldErrors } from "../../components/list/fieldErrors";
import { EMPTY_VALUE, formatContextFor, formatDateTime, formatDuration } from "../../format";
import { useT } from "../../i18n/useT";
import { passengerLink } from "../passengers/links";
import { CallStatusChip } from "./CallStatusChip";
import { CANCELLABLE, cancelReasonText, pickupWindow } from "./callText";
import { stopLabel } from "./stops";

const REASONS: CancelReason[] = ["rider_request", "duplicate", "entered_by_mistake", "other"];

interface CallDrawerProps {
  open: boolean;
  /** The call shown; kept while the drawer closes. */
  call: Call | null;
  region: Region;
  /** May cancel (permission and provider allow it). */
  canCancel: boolean;
  /** The call changed (cancelled): the drawer now shows this version. */
  onChanged: (call: Call) => void;
  onClose: () => void;
}

export function CallDrawer({ open, call, region, canCancel, onChanged, onClose }: CallDrawerProps) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const stops = useAllStops(region.id);
  const [cancelling, setCancelling] = useState(false);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const stop = (id: string) => stopLabel(stops.data, id, i18n.language, region.default_locale);
  const window = call ? pickupWindow(call, region.timezone) : null;
  const time = (value: string | null | undefined) =>
    value ? formatDateTime(value, ctx) : EMPTY_VALUE;

  return (
    <Drawer
      open={open}
      width={600}
      onClose={onClose}
      destroyOnHidden
      title={
        call && (
          <Flex gap={8} align="center" wrap>
            {t("support:call.detailTitle", { passenger: call.passenger_public_id ?? "" })}
            <CallStatusChip status={call.status} />
          </Flex>
        )
      }
      extra={
        call &&
        canCancel &&
        CANCELLABLE.includes(call.status) && (
          <Button size="small" danger onClick={() => setCancelling(true)}>
            {t("support:call.cancel.action")}
          </Button>
        )
      }
    >
      {call && (
        <Descriptions size="small" column={1} bordered>
          <Descriptions.Item label={t("support:call.field.passengerId")}>
            {call.passenger_public_id && user.permissions.includes("passengers.view") ? (
              <Link to={passengerLink(call.passenger_public_id)}>{call.passenger_public_id}</Link>
            ) : (
              (call.passenger_public_id ?? EMPTY_VALUE)
            )}
          </Descriptions.Item>
          <Descriptions.Item label={t("support:call.field.nickname")}>
            {call.passenger_nickname ?? EMPTY_VALUE}
          </Descriptions.Item>
          <Descriptions.Item label={t("support:call.field.phoneLast4")}>
            {call.passenger_phone_last4 ?? EMPTY_VALUE}
          </Descriptions.Item>
          <Descriptions.Item label={t("support:call.field.bookingType")}>
            {t(`support:call.bookingType.${call.booking_type}`)}
          </Descriptions.Item>
          {call.reserved_for && (
            <Descriptions.Item label={t("support:call.field.reservedFor")}>
              {time(call.reserved_for)}
            </Descriptions.Item>
          )}
          <Descriptions.Item label={t("support:call.field.requestedAt")}>
            {time(call.requested_at)}
          </Descriptions.Item>
          <Descriptions.Item label={t("support:call.field.channel")}>
            {t(`support:call.channel.${call.channel}`)}
            {call.created_by_user_id && ` · ${t("support:call.staffRegistered")}`}
          </Descriptions.Item>
          <Descriptions.Item label={t("support:call.field.partySize")}>
            {call.party_size}
          </Descriptions.Item>
          <Descriptions.Item label={t("support:call.field.pickupStop")}>
            {stop(call.pickup_stop_id)}
          </Descriptions.Item>
          <Descriptions.Item label={t("support:call.field.dropoffStop")}>
            {stop(call.dropoff_stop_id)}
          </Descriptions.Item>
          <Descriptions.Item label={t("support:call.field.vehicleName")}>
            {call.vehicle_name
              ? `${call.vehicle_name}${call.vehicle_plate ? ` (${call.vehicle_plate})` : ""}`
              : EMPTY_VALUE}
          </Descriptions.Item>
          <Descriptions.Item label={t("support:call.field.estimatedWait")}>
            {formatDuration(call.est_wait_s, ctx)}
          </Descriptions.Item>
          {window && (
            <Descriptions.Item label={t("support:call.field.pickupWindow")}>
              {t("support:call.window", window)}
            </Descriptions.Item>
          )}
          <Descriptions.Item label={t("support:call.field.pickupDropoff")}>
            {`${time(call.picked_up_at)} / ${time(call.dropped_off_at)}`}
          </Descriptions.Item>
          {call.cancel_reason && (
            <Descriptions.Item label={t("support:call.field.cancelReason")}>
              {cancelReasonText(call.cancel_reason, t)}
            </Descriptions.Item>
          )}
        </Descriptions>
      )}
      {call && (
        <CancelCallModal
          open={cancelling}
          call={call}
          region={region}
          onClose={() => setCancelling(false)}
          onCancelled={(updated) => {
            setCancelling(false);
            onChanged(updated);
          }}
        />
      )}
    </Drawer>
  );
}

interface CancelCallModalProps {
  open: boolean;
  call: Call;
  region: Region;
  onClose: () => void;
  onCancelled: (call: Call) => void;
}

function CancelCallModal({ open, call, region, onClose, onCancelled }: CancelCallModalProps) {
  const { t } = useT();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<CallCancelIn>();
  const writes = useCallWrites(region.id);
  const reason = Form.useWatch("reason", form);

  const cancel = async (values: CallCancelIn) => {
    try {
      const updated = await writes.cancel.mutateAsync({ id: call.id, body: values });
      void message.success(t("support:call.cancel.done"));
      onCancelled(updated);
    } catch (error) {
      if (!showFieldErrors(form, error, ["reason", "note"], t)) {
        void message.error(errorText(error, t));
      }
    }
  };

  return (
    <Modal
      open={open}
      title={t("support:call.cancel.title")}
      okText={t("support:call.cancel.action")}
      okButtonProps={{ danger: true, loading: writes.cancel.isPending }}
      cancelText={t("support:call.cancel.keep")}
      onOk={() => form.submit()}
      onCancel={onClose}
      destroyOnHidden
    >
      <p>{t("support:call.cancel.text")}</p>
      <Form<CallCancelIn>
        form={form}
        layout="vertical"
        initialValues={{ reason: "rider_request" }}
        onFinish={(values) => void cancel(values)}
      >
        <Form.Item name="reason" label={t("support:call.field.cancelReason")}>
          <Select
            options={REASONS.map((value) => ({
              value,
              label: t(`support:call.cancelReason.${value}`),
            }))}
          />
        </Form.Item>
        <Form.Item
          name="note"
          label={t("support:call.cancel.note")}
          rules={
            reason === "other"
              ? [{ required: true, whitespace: true, message: t("errors:field.missing") }]
              : []
          }
        >
          <Input.TextArea maxLength={200} rows={2} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
