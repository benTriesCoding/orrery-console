// "Register a call" for a phone-in rider (FR-CS-02): find the rider (or register a new one),
// choose on demand or a reservation (date and time in the region's own time), the pickup and
// drop-off stops from searchable lists or the map, the number of riders and how the call came
// in. The first button asks the server for the expected wait and the pickup window to offer
// the rider (D-194; a reservation time without room is refused); changing anything asks again;
// the second registers the call, which the simulation then dispatches like any other.
import { PlusOutlined } from "@ant-design/icons";
import {
  Alert,
  Button,
  Col,
  DatePicker,
  Flex,
  Form,
  InputNumber,
  Radio,
  Row,
  Select,
  TimePicker,
} from "antd";
import { useMemo, useState } from "react";

import { useAllStops, useCallWrites } from "../../api/queries";
import type { CallEstimate, Passenger, Region, Stop } from "../../api/types";
import { FormDrawer } from "../../components/list/FormDrawer";
import { STAY_OPEN } from "../../components/list/stayOpen";
import { EMPTY_VALUE, formatContextFor, formatDuration } from "../../format";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import {
  CALL_FIELDS,
  type CallFormValues,
  callRules,
  MAX_PARTY,
  newCallValues,
  servesBooking,
  toCallIn,
} from "./callForm";
import { pickupWindow } from "./callText";
import { NewPassengerModal } from "./NewPassengerModal";
import { PassengerSelect } from "./PassengerSelect";
import { type StopField, StopPicker } from "./StopPicker";

interface RegisterCallDrawerProps {
  open: boolean;
  region: Region;
  onClose: () => void;
}

export function RegisterCallDrawer({ open, region, onClose }: RegisterCallDrawerProps) {
  const { t, i18n } = useT();
  const [form] = Form.useForm<CallFormValues>();
  const writes = useCallWrites(region.id);
  const stops = useAllStops(region.id);
  const [estimate, setEstimate] = useState<CallEstimate | null>(null);
  const [newPassenger, setNewPassenger] = useState(false);
  const [registered, setRegistered] = useState<Passenger[]>([]);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const rules = useMemo(() => callRules(t), [t]);
  const bookingType = Form.useWatch("booking_type", form) ?? "on_demand";
  const pickup = Form.useWatch("pickup_stop_id", form);
  const dropoff = Form.useWatch("dropoff_stop_id", form);

  const usable = (stops.data ?? []).filter((stop) => stop.status !== "inactive");
  const choices: Record<StopField, Stop[]> = {
    pickup_stop_id: usable.filter((stop) => servesBooking(stop, bookingType)),
    dropoff_stop_id: usable,
  };
  const options = (list: Stop[]) =>
    list.map((stop) => ({
      value: stop.id,
      label: `${stop.code} · ${localizedText(stop.name, i18n.language, region.default_locale)}`,
    }));

  const submit = async (values: CallFormValues) => {
    const body = toCallIn(values, region.timezone);
    if (!estimate) {
      setEstimate(await writes.estimate.mutateAsync(body));
      return STAY_OPEN;
    }
    await writes.create.mutateAsync(body);
    return undefined;
  };

  const close = () => {
    setEstimate(null);
    onClose();
  };

  const estimateText = () => {
    if (!estimate) {
      return null;
    }
    // The window the rider is offered (D-194); "–" if an older server sends none.
    const window = pickupWindow(estimate, region.timezone) ?? {
      from: EMPTY_VALUE,
      until: EMPTY_VALUE,
    };
    if (bookingType === "reservation") {
      return t("support:call.estimate.reservation", window);
    }
    return estimate.available
      ? t("support:call.estimate.wait", {
          wait: formatDuration(estimate.est_wait_s, ctx),
          vehicle: estimate.vehicle_name ?? "",
          ...window,
        })
      : t("support:call.estimate.none");
  };

  return (
    <>
      <FormDrawer<CallFormValues>
        open={open}
        title={t("support:call.registerTitle")}
        form={form}
        initialValues={newCallValues()}
        fields={CALL_FIELDS}
        onSubmit={submit}
        onValuesChange={() => setEstimate(null)}
        submitLabel={t(estimate ? "support:call.estimate.confirm" : "support:call.estimate.check")}
        onClose={close}
        width={640}
      >
        <Form.Item label={t("support:call.field.passenger")} required>
          <Flex gap={8}>
            <Form.Item name="passenger_id" rules={rules.passenger_id} noStyle>
              <PassengerSelect regionId={region.id} extra={registered} />
            </Form.Item>
            <Button icon={<PlusOutlined />} onClick={() => setNewPassenger(true)}>
              {t("support:call.newPassenger")}
            </Button>
          </Flex>
        </Form.Item>
        <Form.Item
          name="booking_type"
          label={t("support:call.field.bookingType")}
          rules={rules.booking_type}
        >
          <Radio.Group
            optionType="button"
            buttonStyle="solid"
            options={(["on_demand", "reservation"] as const).map((value) => ({
              value,
              label: t(`support:call.bookingType.${value}`),
            }))}
            // A pickup that does not take the new booking type has to be chosen again.
            onChange={() => form.setFieldValue("pickup_stop_id", undefined)}
          />
        </Form.Item>
        {bookingType === "reservation" && (
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item
                name="reserved_for"
                label={t("support:call.field.reservationDate")}
                rules={rules.reserved_for}
              >
                <DatePicker style={{ width: "100%" }} format="YYYY-MM-DD" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                name="reserved_time"
                label={t("support:call.field.reservationTime")}
                rules={rules.reserved_time}
              >
                <TimePicker style={{ width: "100%" }} format="HH:mm" minuteStep={5} />
              </Form.Item>
            </Col>
          </Row>
        )}
        <Row gutter={12}>
          <Col span={12}>
            <Form.Item
              name="pickup_stop_id"
              label={t("support:call.field.pickupStop")}
              rules={rules.pickup_stop_id}
            >
              <Select
                showSearch
                optionFilterProp="label"
                options={options(choices.pickup_stop_id)}
              />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item
              name="dropoff_stop_id"
              label={t("support:call.field.dropoffStop")}
              rules={rules.dropoff_stop_id}
              dependencies={["pickup_stop_id"]}
            >
              <Select
                showSearch
                optionFilterProp="label"
                options={options(choices.dropoff_stop_id)}
              />
            </Form.Item>
          </Col>
        </Row>
        <Form.Item>
          <StopPicker
            region={region}
            choices={choices}
            values={{ pickup_stop_id: pickup, dropoff_stop_id: dropoff }}
            onPick={(field, stop) => {
              form.setFieldValue(field, stop.id);
              setEstimate(null); // setFieldValue does not count as a change of the form
              void form.validateFields([field]).catch(() => undefined);
            }}
          />
        </Form.Item>
        <Row gutter={12}>
          <Col span={12}>
            <Form.Item
              name="party_size"
              label={t("support:call.field.partySize")}
              rules={rules.party_size}
              extra={`1–${MAX_PARTY}`}
            >
              <InputNumber precision={0} style={{ width: "100%" }} />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="channel" label={t("support:call.field.channel")} rules={rules.channel}>
              <Radio.Group
                options={(["phone", "staff"] as const).map((value) => ({
                  value,
                  label: t(`support:call.channel.${value}`),
                }))}
              />
            </Form.Item>
          </Col>
        </Row>
        {estimate && (
          <Alert
            type={estimate.available ? "info" : "warning"}
            showIcon
            message={t("support:call.field.estimatedWait")}
            description={estimateText()}
          />
        )}
      </FormDrawer>
      <NewPassengerModal
        open={newPassenger}
        region={region}
        onClose={() => setNewPassenger(false)}
        onCreated={(passenger) => {
          setRegistered((current) => [passenger, ...current]);
          form.setFieldValue("passenger_id", passenger.id);
          setEstimate(null);
          setNewPassenger(false);
        }}
      />
    </>
  );
}
