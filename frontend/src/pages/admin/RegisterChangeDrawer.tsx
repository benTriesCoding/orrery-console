// Register a scheduled change (FR-ADM-01 "create (upload file, apply time, reason)"): what the
// file changes (an operator's schedule, FR-OPS-04, or service areas, FR-MAP-03), the file, its
// check and preview (the schedule's week view, or the areas it adds and changes on a map;
// or every problem), then when it applies and why. Nothing changes before that time.
import { UploadOutlined } from "@ant-design/icons";
import {
  Alert,
  App as AntApp,
  Button,
  DatePicker,
  Divider,
  Drawer,
  Flex,
  Form,
  Input,
  Radio,
  Select,
  Typography,
  Upload,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useMemo, useState } from "react";

import { isApiError } from "../../api/problem";
import {
  useOperators,
  useScheduleUpload,
  useServiceAreaWrites,
  useVehicles,
} from "../../api/queries";
import type { AreaImportResult, Region, SchedulePreview } from "../../api/types";
import { errorText, fieldErrorText } from "../../components/list/fieldErrors";
import {
  formatContextFor,
  formatDateTime,
  fromWallClock,
  regionToday,
  timeZoneLabel,
} from "../../format";
import { useT } from "../../i18n/useT";
import { featureProblem } from "../map/areaForm";
import { AreaPlan } from "../map/AreaPlan";
import { GEOJSON_ACCEPT } from "../map/ImportAreasModal";
import { previewBlocks, rowProblem } from "../operations/schedule";
import { ScheduleWeek } from "../operations/ScheduleWeek";
import { XLSX_ACCEPT } from "../operations/UploadScheduleDrawer";
import type { OfferedType } from "./changeText";

const DATE_TIME = "YYYY-MM-DD HH:mm";
const MAX_REASON = 500;
const ALL_VEHICLES = { page_size: 100, sort: "display_name:asc" } as const;

interface WhenValues {
  apply_at: Dayjs | null;
  reason: string;
}

type Checked =
  | { type: "schedule"; preview: SchedulePreview }
  | { type: "service_areas"; plan: AreaImportResult };

interface RegisterChangeDrawerProps {
  open: boolean;
  region: Region;
  /** The types this user may register (schedule needs operations.edit, areas map rights). */
  types: OfferedType[];
  onClose: () => void;
}

export function RegisterChangeDrawer({ open, region, types, onClose }: RegisterChangeDrawerProps) {
  const { t, i18n } = useT();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<WhenValues>();
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const upload = useScheduleUpload(region.id);
  const areaWrites = useServiceAreaWrites(region.id);
  const operators = useOperators(region.id);
  const vehicles = useVehicles(region.id, ALL_VEHICLES);
  const [type, setType] = useState<OfferedType>(types[0] ?? "schedule");
  const [operatorId, setOperatorId] = useState<string | undefined>(undefined);
  const [file, setFile] = useState<File | null>(null);
  const [checked, setChecked] = useState<Checked | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [weekday, setWeekday] = useState(0);
  const operatorList = operators.data?.items ?? [];
  const operator = operatorId ?? operatorList[0]?.id;
  const operatorVehicles = (vehicles.data?.items ?? [])
    .filter((vehicle) => vehicle.operator_id === operator)
    .map((vehicle) => ({ id: vehicle.id, name: vehicle.display_name }));
  const tomorrow = dayjs(regionToday(region.timezone)).add(1, "day").startOf("day");

  const forget = () => {
    setFile(null);
    setChecked(null);
    setProblems([]);
  };
  const close = () => {
    forget();
    form.resetFields();
    onClose();
  };

  const showProblems = (error: unknown) => {
    if (isApiError(error) && error.fieldErrors.length > 0) {
      setProblems(
        error.fieldErrors.map((fieldError) => {
          const text = fieldErrorText(fieldError, t);
          return fieldError.field.startsWith("features.")
            ? featureProblem(fieldError.field, text, t)
            : rowProblem(fieldError.field, text, t);
        }),
      );
    } else {
      setProblems([errorText(error, t)]);
    }
  };

  const check = async (chosen: File) => {
    forget();
    setFile(chosen);
    try {
      if (type === "schedule" && operator) {
        const preview = await upload.check.mutateAsync({ file: chosen, operatorId: operator });
        setChecked({ type, preview });
        setWeekday(preview.blocks[0]?.weekday ?? 0);
      } else if (type === "service_areas") {
        const plan = await areaWrites.importFile.mutateAsync({ file: chosen, dryRun: true });
        setChecked({ type, plan });
      }
    } catch (error) {
      showProblems(error);
    }
  };

  const save = async (values: WhenValues) => {
    if (!file || !checked) {
      return;
    }
    try {
      const change = await upload.register.mutateAsync({
        change_type: checked.type,
        file,
        apply_at: fromWallClock(values.apply_at, region.timezone) ?? "",
        reason: values.reason.trim(),
        operator_id: checked.type === "schedule" ? operator : undefined,
      });
      void message.success(
        t("admin:changes.scheduled", { time: formatDateTime(change.apply_at, ctx) }),
      );
      close();
    } catch (error) {
      if (!isApiError(error)) {
        void message.error(errorText(error, t));
        return;
      }
      const own = error.fieldErrors.filter((fieldError) =>
        ["apply_at", "reason"].includes(fieldError.field),
      );
      form.setFields(
        own.map((fieldError) => ({
          name: fieldError.field as keyof WhenValues,
          errors: [fieldErrorText(fieldError, t)],
        })),
      );
      if (own.length < error.fieldErrors.length) {
        showProblems(error); // the file changed on disk, or the fleet in the meantime
      } else if (own.length === 0) {
        void message.error(errorText(error, t));
      }
    }
  };

  return (
    <Drawer
      open={open}
      title={t("admin:changes.registerTitle")}
      width={960}
      onClose={close}
      destroyOnHidden
      footer={
        <Flex justify="flex-end" gap={8}>
          <Button onClick={close}>{t("list:form.cancel")}</Button>
          <Button
            type="primary"
            disabled={!checked}
            loading={upload.register.isPending}
            onClick={() => form.submit()}
          >
            {t("admin:changes.submit")}
          </Button>
        </Flex>
      }
    >
      <Flex vertical gap={12}>
        <Typography.Text type="secondary">{t("admin:changes.intro")}</Typography.Text>
        <Flex vertical gap={4}>
          <Typography.Text strong>{t("admin:changes.field.type")}</Typography.Text>
          <Radio.Group
            value={type}
            onChange={(event) => {
              setType(event.target.value as OfferedType);
              forget();
            }}
            options={types.map((value) => ({
              value,
              label: t(`admin:changes.type.${value}`),
            }))}
          />
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {t(`admin:changes.typeHint.${type}`)}
          </Typography.Text>
        </Flex>
        {type === "schedule" && (
          <Flex vertical gap={4}>
            <Typography.Text strong>{t("admin:changes.field.operator")}</Typography.Text>
            <Select
              style={{ width: 260 }}
              aria-label={t("admin:changes.field.operator")}
              value={operator}
              options={operatorList.map((item) => ({ value: item.id, label: item.name }))}
              onChange={(value: string) => {
                setOperatorId(value);
                forget();
              }}
            />
          </Flex>
        )}
        <Flex gap={8} wrap align="center">
          <Upload
            accept={type === "schedule" ? XLSX_ACCEPT : GEOJSON_ACCEPT}
            maxCount={1}
            showUploadList={false}
            beforeUpload={(chosen) => {
              void check(chosen);
              return false; // checked by the server, nothing uploaded by antd
            }}
          >
            <Button
              icon={<UploadOutlined />}
              loading={upload.check.isPending || areaWrites.importFile.isPending}
            >
              {t("admin:changes.choose")}
            </Button>
          </Upload>
          {file && <Typography.Text>{file.name}</Typography.Text>}
        </Flex>
        {problems.length > 0 && (
          <Alert
            type="error"
            showIcon
            message={t("admin:changes.invalid")}
            description={
              <ul style={{ margin: 0, paddingInlineStart: 18 }}>
                {problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            }
          />
        )}
        {checked?.type === "schedule" && (
          <>
            <Alert
              type="success"
              showIcon
              message={t("admin:changes.checkedSchedule", {
                blocks: checked.preview.blocks.length,
                vehicles: checked.preview.vehicles,
              })}
            />
            <ScheduleWeek
              blocks={previewBlocks(checked.preview)}
              vehicles={operatorVehicles}
              view="chart"
              weekday={weekday}
              onWeekday={setWeekday}
            />
          </>
        )}
        {checked?.type === "service_areas" && (
          <>
            <Alert
              type="success"
              showIcon
              message={t("admin:changes.checkedAreas", {
                created: checked.plan.created,
                updated: checked.plan.updated,
              })}
            />
            <AreaPlan items={checked.plan.items} region={region} />
          </>
        )}
        <Divider style={{ margin: "4px 0" }} />
        <Form<WhenValues>
          form={form}
          layout="vertical"
          disabled={!checked}
          initialValues={{ apply_at: tomorrow, reason: "" }}
          onFinish={(values) => void save(values)}
          requiredMark
        >
          <Form.Item
            name="apply_at"
            label={`${t("admin:changes.field.applyAt")} (${timeZoneLabel(ctx)})`}
            extra={t("admin:changes.applyHint")}
            rules={[{ required: true, message: t("errors:field.missing") }]}
          >
            <DatePicker showTime={{ format: "HH:mm" }} format={DATE_TIME} style={{ width: 240 }} />
          </Form.Item>
          <Form.Item
            name="reason"
            label={t("admin:changes.field.reason")}
            rules={[
              { required: true, whitespace: true, message: t("errors:field.missing") },
              {
                max: MAX_REASON,
                message: t("errors:field.string_too_long", { max_length: MAX_REASON }),
              },
            ]}
          >
            <Input.TextArea rows={2} maxLength={MAX_REASON} showCount />
          </Form.Item>
        </Form>
      </Flex>
    </Drawer>
  );
}
