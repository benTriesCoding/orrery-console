// Upload a schedule (FR-OPS-04): download the template (filled with the operator's schedule in
// effect), choose the filled-in file, see it checked and previewed (the same week view as the
// Schedule page, or every problem by row), then choose when it applies and why. Saving
// registers a scheduled change (FR-ADM-01); nothing changes before its time.
import { DownloadOutlined, UploadOutlined } from "@ant-design/icons";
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
  Typography,
  Upload,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useMemo, useState } from "react";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { isApiError } from "../../api/problem";
import { useScheduleUpload } from "../../api/queries";
import type { Region, SchedulePreview } from "../../api/types";
import { errorText, fieldErrorText } from "../../components/list/fieldErrors";
import {
  formatContextFor,
  formatDateTime,
  fromWallClock,
  regionToday,
  timeZoneLabel,
} from "../../format";
import { useT } from "../../i18n/useT";
import { previewBlocks, rowProblem, type ScheduleView } from "./schedule";
import { ScheduleWeek } from "./ScheduleWeek";

export const XLSX_ACCEPT =
  ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const DATE_TIME = "YYYY-MM-DD HH:mm";
const MAX_REASON = 500;

interface WhenValues {
  apply_at: Dayjs | null;
  reason: string;
}

interface UploadScheduleDrawerProps {
  open: boolean;
  region: Region;
  operatorId: string;
  operatorName: string;
  /** The operator's vehicles (id and name), for the preview's rows. */
  vehicles: { id: string; name: string }[];
  view: ScheduleView;
  onClose: () => void;
}

export function UploadScheduleDrawer({
  open,
  region,
  operatorId,
  operatorName,
  vehicles,
  view,
  onClose,
}: UploadScheduleDrawerProps) {
  const { t, i18n } = useT();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<WhenValues>();
  const upload = useScheduleUpload(region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<SchedulePreview | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [weekday, setWeekday] = useState(0);
  const blocks = useMemo(() => (preview ? previewBlocks(preview) : []), [preview]);

  const reset = () => {
    setFile(null);
    setPreview(null);
    setProblems([]);
    form.resetFields();
  };
  const close = () => {
    reset();
    onClose();
  };

  const check = async (chosen: File) => {
    setFile(chosen);
    setPreview(null);
    setProblems([]);
    try {
      const checked = await upload.check.mutateAsync({ file: chosen, operatorId });
      setPreview(checked);
      setWeekday(checked.blocks[0]?.weekday ?? 0);
    } catch (error) {
      if (isApiError(error) && error.fieldErrors.length > 0) {
        setProblems(
          error.fieldErrors.map((fieldError) =>
            rowProblem(fieldError.field, fieldErrorText(fieldError, t), t),
          ),
        );
      } else {
        setProblems([errorText(error, t)]);
      }
    }
  };

  const downloadTemplate = () =>
    downloadFile(
      api.GET("/api/v1/schedules/template", {
        params: { query: { region_id: region.id, operator_id: operatorId } },
        parseAs: "blob",
      }),
    ).catch((error: unknown) => void message.error(errorText(error, t)));

  const save = async (values: WhenValues) => {
    if (!file || !preview) {
      return;
    }
    const applyAt = fromWallClock(values.apply_at, region.timezone);
    try {
      const change = await upload.register.mutateAsync({
        change_type: "schedule",
        file,
        apply_at: applyAt ?? "",
        reason: values.reason.trim(),
        operator_id: operatorId,
      });
      void message.success(
        t("operations:upload.scheduled", { time: formatDateTime(change.apply_at, ctx) }),
      );
      close();
    } catch (error) {
      const shown =
        isApiError(error) &&
        error.fieldErrors.some((fieldError) => ["apply_at", "reason"].includes(fieldError.field));
      if (isApiError(error)) {
        form.setFields(
          error.fieldErrors
            .filter((fieldError) => ["apply_at", "reason"].includes(fieldError.field))
            .map((fieldError) => ({
              name: fieldError.field as keyof WhenValues,
              errors: [fieldErrorText(fieldError, t)],
            })),
        );
      }
      if (!shown) {
        void message.error(errorText(error, t));
      }
    }
  };

  // By default the change applies at the start of tomorrow, the region's time.
  const tomorrow = dayjs(regionToday(region.timezone)).add(1, "day").startOf("day");

  return (
    <Drawer
      open={open}
      title={t("operations:upload.title", { operator: operatorName })}
      width={960}
      onClose={close}
      destroyOnHidden
      footer={
        <Flex justify="flex-end" gap={8}>
          <Button onClick={close}>{t("list:form.cancel")}</Button>
          <Button
            type="primary"
            disabled={!preview}
            loading={upload.register.isPending}
            onClick={() => form.submit()}
          >
            {t("operations:upload.submit")}
          </Button>
        </Flex>
      }
    >
      <Flex vertical gap={12}>
        <Typography.Title level={5} style={{ margin: 0 }}>
          {t("operations:upload.fileStep")}
        </Typography.Title>
        <Typography.Text type="secondary">{t("operations:upload.intro")}</Typography.Text>
        <Flex gap={8} wrap align="center">
          <Button icon={<DownloadOutlined />} onClick={() => void downloadTemplate()}>
            {t("operations:upload.template")}
          </Button>
          <Upload
            accept={XLSX_ACCEPT}
            maxCount={1}
            showUploadList={false}
            beforeUpload={(chosen) => {
              void check(chosen);
              return false; // checked by the server, nothing uploaded by antd
            }}
          >
            <Button icon={<UploadOutlined />} loading={upload.check.isPending}>
              {t("operations:upload.choose")}
            </Button>
          </Upload>
          {file && <Typography.Text>{file.name}</Typography.Text>}
        </Flex>
        {problems.length > 0 && (
          <Alert
            type="error"
            showIcon
            message={t("operations:upload.invalid")}
            description={
              <ul style={{ margin: 0, paddingInlineStart: 18 }}>
                {problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            }
          />
        )}
        {preview && (
          <>
            <Alert
              type="success"
              showIcon
              message={t("operations:upload.checked", {
                blocks: preview.blocks.length,
                vehicles: preview.vehicles,
              })}
            />
            <ScheduleWeek
              blocks={blocks}
              vehicles={vehicles}
              view={view}
              weekday={weekday}
              onWeekday={setWeekday}
            />
          </>
        )}
        <Divider style={{ margin: "4px 0" }} />
        <Typography.Title level={5} style={{ margin: 0 }}>
          {t("operations:upload.whenStep")}
        </Typography.Title>
        <Form<WhenValues>
          form={form}
          layout="vertical"
          disabled={!preview}
          initialValues={{ apply_at: tomorrow, reason: "" }}
          onFinish={(values) => void save(values)}
          requiredMark
        >
          <Form.Item
            name="apply_at"
            label={t("operations:upload.applyAt", { zone: timeZoneLabel(ctx) })}
            extra={t("operations:upload.applyHint")}
            rules={[{ required: true, message: t("errors:field.missing") }]}
          >
            <DatePicker showTime={{ format: "HH:mm" }} format={DATE_TIME} style={{ width: 240 }} />
          </Form.Item>
          <Form.Item
            name="reason"
            label={t("operations:upload.reason")}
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
