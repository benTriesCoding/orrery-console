// The vehicle drawer (FR-LIST-05/06, FR-FLEET-02..04, FR-FLEET-06): the create form
// ("Register"), or a vehicle's details with its form, its status actions and its last 20
// trips. Users without edit rights see the same drawer read-only.
import { App as AntApp, Button, Col, Flex, Form, Input, InputNumber, Row, Select } from "antd";
import { useMemo } from "react";

import { useVehicleWrites } from "../../api/queries";
import type { FuelType, Operator, Region, Vehicle, VehicleStatus } from "../../api/types";
import { errorText } from "../../components/list/fieldErrors";
import { FormDrawer } from "../../components/list/FormDrawer";
import { useT } from "../../i18n/useT";
import {
  changedFields,
  defaultEfficiencyUnit,
  EFFICIENCY_UNITS,
  FUEL_TYPES,
  latestModelYear,
  newVehicleValues,
  platePattern,
  toVehicleIn,
  VEHICLE_FIELDS,
  type VehicleFormValues,
  vehicleRules,
  vehicleValues,
} from "./vehicleForm";
import { VehicleStatusChip } from "./VehicleStatusChip";
import { VehicleTrips } from "./VehicleTrips";

/** Which status actions a vehicle offers: the two statuses it is not in. */
const ACTIONS: { status: VehicleStatus; action: "activate" | "maintenance" | "deactivate" }[] = [
  { status: "active", action: "activate" },
  { status: "maintenance", action: "maintenance" },
  { status: "inactive", action: "deactivate" },
];

interface VehicleDrawerProps {
  open: boolean;
  /** The vehicle shown; null = a new one (Register). */
  vehicle: Vehicle | null;
  region: Region;
  operators: Operator[];
  /** May save the form and change the status (permission and provider allow it). */
  canEdit: boolean;
  /** Show the last 20 trips (operations.view). */
  showTrips: boolean;
  /** A status change succeeded: the drawer now shows this version of the vehicle. */
  onChanged: (vehicle: Vehicle) => void;
  onClose: () => void;
}

export function VehicleDrawer({
  open,
  vehicle,
  region,
  operators,
  canEdit,
  showTrips,
  onChanged,
  onClose,
}: VehicleDrawerProps) {
  const { t } = useT();
  const { message, modal } = AntApp.useApp();
  const [form] = Form.useForm<VehicleFormValues>();
  const writes = useVehicleWrites(region.id);

  const rules = useMemo(
    () =>
      vehicleRules(t, {
        plate: platePattern(region.plate_pattern),
        latestYear: latestModelYear(region.timezone),
      }),
    [t, region.plate_pattern, region.timezone],
  );

  const save = async (values: VehicleFormValues) => {
    if (!vehicle) {
      await writes.create.mutateAsync(toVehicleIn(values));
      return;
    }
    const body = changedFields(vehicle, values);
    if (Object.keys(body).length > 0) {
      await writes.update.mutateAsync({ id: vehicle.id, body });
    }
  };

  const changeStatus = (current: Vehicle, status: VehicleStatus) => {
    const run = async () => {
      try {
        const updated = await writes.setStatus.mutateAsync({ id: current.id, status });
        void message.success(
          t("fleet:vehicle.statusChanged", {
            name: updated.display_name,
            status: t(`fleet:status.${updated.status}`),
          }),
        );
        onChanged(updated);
      } catch (error) {
        void message.error(errorText(error, t));
      }
    };
    if (status === "active") {
      void run();
      return;
    }
    modal.confirm({
      title: t(
        status === "maintenance"
          ? "fleet:vehicle.maintenanceTitle"
          : "fleet:vehicle.deactivateTitle",
        { name: current.display_name },
      ),
      content: t("fleet:vehicle.offMapText"),
      okText: t(`fleet:action.${status === "maintenance" ? "maintenance" : "deactivate"}`),
      okButtonProps: { danger: status === "inactive" },
      cancelText: t("list:form.cancel"),
      onOk: run,
    });
  };

  const statusActions =
    vehicle && canEdit ? (
      <Flex gap={8}>
        {ACTIONS.filter((item) => item.status !== vehicle.status).map((item) => (
          <Button
            key={item.status}
            size="small"
            danger={item.status === "inactive"}
            loading={
              writes.setStatus.isPending && writes.setStatus.variables?.status === item.status
            }
            onClick={() => changeStatus(vehicle, item.status)}
          >
            {t(`fleet:action.${item.action}`)}
          </Button>
        ))}
      </Flex>
    ) : null;

  const title = vehicle ? (
    <Flex gap={8} align="center" wrap>
      {t("fleet:vehicle.title", { name: vehicle.display_name })}
      <VehicleStatusChip status={vehicle.status} />
    </Flex>
  ) : (
    t("fleet:vehicle.newTitle")
  );

  return (
    <FormDrawer<VehicleFormValues>
      open={open}
      title={title}
      form={form}
      initialValues={vehicle ? vehicleValues(vehicle) : newVehicleValues(operators)}
      fields={VEHICLE_FIELDS}
      onSubmit={save}
      onClose={onClose}
      readOnly={!canEdit}
      headerActions={statusActions}
      width={560}
      below={vehicle && showTrips ? <VehicleTrips vehicleId={vehicle.id} region={region} /> : null}
    >
      <Form.Item
        name="operator_id"
        label={t("fleet:vehicle.field.operator")}
        rules={rules.operator_id}
      >
        <Select
          options={operators.map((operator) => ({ value: operator.id, label: operator.name }))}
        />
      </Form.Item>
      <Row gutter={12}>
        <Col span={12}>
          <Form.Item
            name="display_name"
            label={t("fleet:vehicle.field.displayName")}
            rules={rules.display_name}
          >
            <Input maxLength={20} />
          </Form.Item>
        </Col>
        <Col span={12}>
          <Form.Item
            name="plate_number"
            label={t("fleet:vehicle.field.plateNumber")}
            rules={rules.plate_number}
            extra={region.plate_pattern ? t("fleet:vehicle.plateHint") : undefined}
          >
            <Input maxLength={20} />
          </Form.Item>
        </Col>
      </Row>
      <Form.Item name="model" label={t("fleet:vehicle.field.model")} rules={rules.model}>
        <Input maxLength={100} />
      </Form.Item>
      <Row gutter={12}>
        <Col span={8}>
          <Form.Item
            name="model_year"
            label={t("fleet:vehicle.field.modelYear")}
            rules={rules.model_year}
          >
            <InputNumber precision={0} style={{ width: "100%" }} />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item
            name="capacity"
            label={t("fleet:vehicle.field.capacity")}
            rules={rules.capacity}
          >
            <InputNumber precision={0} style={{ width: "100%" }} />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item
            name="wheelchair_spaces"
            label={t("fleet:vehicle.field.wheelchairSpaces")}
            rules={rules.wheelchair_spaces}
          >
            <InputNumber precision={0} style={{ width: "100%" }} />
          </Form.Item>
        </Col>
      </Row>
      <Row gutter={12}>
        <Col span={8}>
          <Form.Item
            name="fuel_type"
            label={t("fleet:vehicle.field.fuelType")}
            rules={rules.fuel_type}
          >
            <Select
              options={FUEL_TYPES.map((fuel) => ({ value: fuel, label: t(`fleet:fuel.${fuel}`) }))}
              onChange={(fuel: FuelType) =>
                form.setFieldValue(
                  "fuel_efficiency_unit",
                  defaultEfficiencyUnit(fuel, region.distance_unit),
                )
              }
            />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item
            name="fuel_efficiency"
            label={t("fleet:vehicle.field.fuelEfficiency")}
            rules={rules.fuel_efficiency}
          >
            <InputNumber step={0.1} style={{ width: "100%" }} />
          </Form.Item>
        </Col>
        <Col span={8}>
          <Form.Item
            name="fuel_efficiency_unit"
            label={t("fleet:vehicle.field.fuelEfficiencyUnit")}
            rules={rules.fuel_efficiency_unit}
          >
            <Select
              options={EFFICIENCY_UNITS.map((unit) => ({
                value: unit,
                label: t(`fleet:unit.${unit}`),
              }))}
            />
          </Form.Item>
        </Col>
      </Row>
    </FormDrawer>
  );
}
