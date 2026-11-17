// The driver drawer (FR-LIST-05/06, FR-FLEET-11): the create form ("Register"), or a driver's
// details with its form and Activate / Deactivate. The default vehicle list shows only the
// chosen operator's vehicles. Users without edit rights see the same drawer read-only.
import { App as AntApp, Button, Flex, Form, Input, Select } from "antd";
import { useMemo } from "react";

import { useDriverWrites } from "../../api/queries";
import type { Driver, Operator, Region, Vehicle } from "../../api/types";
import { errorText } from "../../components/list/fieldErrors";
import { FormDrawer } from "../../components/list/FormDrawer";
import { StatusChip } from "../../components/list/StatusChip";
import { formatContextFor } from "../../format";
import { useT } from "../../i18n/useT";
import {
  changedDriverFields,
  DRIVER_FIELDS,
  DRIVER_TONE,
  type DriverFormValues,
  driverRules,
  driverValues,
  newDriverValues,
  toDriverIn,
  vehiclesOf,
} from "./driverForm";

export function DriverStatusChip({ active }: { active: boolean }) {
  const { t } = useT();
  const status = active ? "active" : "inactive";
  return <StatusChip tone={DRIVER_TONE[status]}>{t(`fleet:driver.status.${status}`)}</StatusChip>;
}

interface DriverDrawerProps {
  open: boolean;
  /** The driver shown; null = a new one (Register). */
  driver: Driver | null;
  region: Region;
  operators: Operator[];
  vehicles: Vehicle[];
  /** May save and change the status (permission and provider allow it). */
  canEdit: boolean;
  /** A status change succeeded: the drawer now shows this version of the driver. */
  onChanged: (driver: Driver) => void;
  onClose: () => void;
}

export function DriverDrawer({
  open,
  driver,
  region,
  operators,
  vehicles,
  canEdit,
  onChanged,
  onClose,
}: DriverDrawerProps) {
  const { t, i18n } = useT();
  const { message, modal } = AntApp.useApp();
  const [form] = Form.useForm<DriverFormValues>();
  const writes = useDriverWrites(region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const rules = useMemo(
    () => driverRules(t, { ctx, storedPhone: driver?.phone }),
    [t, ctx, driver?.phone],
  );
  const operatorId = Form.useWatch("operator_id", form);

  const save = async (values: DriverFormValues) => {
    if (!driver) {
      await writes.create.mutateAsync(toDriverIn(values));
      return;
    }
    const body = changedDriverFields(driver, values);
    if (Object.keys(body).length > 0) {
      await writes.update.mutateAsync({ id: driver.id, body });
    }
  };

  const setActive = (current: Driver, active: boolean) => {
    const run = async () => {
      try {
        const updated = await writes.update.mutateAsync({
          id: current.id,
          body: { is_active: active },
        });
        const status = t(`fleet:driver.status.${updated.is_active ? "active" : "inactive"}`);
        void message.success(t("fleet:driver.statusChanged", { name: updated.name, status }));
        onChanged(updated);
      } catch (error) {
        void message.error(errorText(error, t));
      }
    };
    if (active) {
      void run();
      return;
    }
    modal.confirm({
      title: t("fleet:driver.deactivateTitle", { name: current.name }),
      content: t("fleet:driver.deactivateText"),
      okText: t("fleet:action.deactivate"),
      okButtonProps: { danger: true },
      cancelText: t("list:form.cancel"),
      onOk: run,
    });
  };

  const statusAction =
    driver && canEdit ? (
      <Button
        size="small"
        danger={driver.is_active}
        loading={writes.update.isPending && writes.update.variables?.body.is_active !== undefined}
        onClick={() => setActive(driver, !driver.is_active)}
      >
        {t(driver.is_active ? "fleet:action.deactivate" : "fleet:action.activate")}
      </Button>
    ) : null;

  const title = driver ? (
    <Flex gap={8} align="center" wrap>
      {t("fleet:driver.title", { name: driver.name })}
      <DriverStatusChip active={driver.is_active} />
    </Flex>
  ) : (
    t("fleet:driver.newTitle")
  );

  return (
    <FormDrawer<DriverFormValues>
      open={open}
      title={title}
      form={form}
      initialValues={
        driver ? driverValues(driver) : newDriverValues(operators.map((item) => item.id))
      }
      fields={DRIVER_FIELDS}
      onSubmit={save}
      onClose={onClose}
      readOnly={!canEdit}
      headerActions={statusAction}
    >
      <Form.Item
        name="operator_id"
        label={t("fleet:driver.field.operator")}
        rules={rules.operator_id}
      >
        <Select
          options={operators.map((operator) => ({ value: operator.id, label: operator.name }))}
          // A vehicle of the previous operator is no longer a valid default vehicle.
          onChange={() => form.setFieldValue("default_vehicle_id", null)}
        />
      </Form.Item>
      <Form.Item name="name" label={t("fleet:driver.field.name")} rules={rules.name}>
        <Input maxLength={100} />
      </Form.Item>
      <Form.Item
        name="phone"
        label={t("fleet:driver.field.mobile")}
        rules={rules.phone}
        extra={canEdit && driver?.phone.includes("*") ? t("fleet:driver.mobileHint") : undefined}
      >
        <Input maxLength={32} inputMode="tel" />
      </Form.Item>
      <Form.Item
        name="default_vehicle_id"
        label={t("fleet:driver.field.defaultVehicle")}
        rules={rules.default_vehicle_id}
        extra={canEdit ? t("fleet:driver.vehicleHint") : undefined}
      >
        <Select
          allowClear
          placeholder={t("fleet:driver.noVehicle")}
          options={vehiclesOf(vehicles, operatorId, driver?.default_vehicle_id).map((vehicle) => ({
            value: vehicle.id,
            label: vehicle.display_name,
          }))}
        />
      </Form.Item>
    </FormDrawer>
  );
}
