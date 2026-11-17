// Import service areas from a GeoJSON file (FR-MAP-03). Choosing a file checks it on the
// server without changing anything (dry run) and shows what the import would do: each area
// with its name, kind and whether it is new or changes an existing area, on a small map.
// Problems are listed per area ("Area 2 – Polygon: ..."). Import stores them all at once.
import { UploadOutlined } from "@ant-design/icons";
import { Alert, App as AntApp, Button, Flex, Modal, Typography, Upload } from "antd";
import { useState } from "react";

import { isApiError } from "../../api/problem";
import { useServiceAreaWrites } from "../../api/queries";
import type { AreaImportResult, Region } from "../../api/types";
import { errorText, fieldErrorText } from "../../components/list/fieldErrors";
import { useT } from "../../i18n/useT";
import { featureProblem } from "./areaForm";
import { AreaPlan } from "./AreaPlan";

export const GEOJSON_ACCEPT = ".geojson,.json,application/geo+json,application/json";

interface ImportAreasModalProps {
  open: boolean;
  region: Region;
  onClose: () => void;
}

export function ImportAreasModal({ open, region, onClose }: ImportAreasModalProps) {
  const { t } = useT();
  const { message } = AntApp.useApp();
  const writes = useServiceAreaWrites(region.id);
  const [file, setFile] = useState<File | null>(null);
  const [plan, setPlan] = useState<AreaImportResult | null>(null);
  const [problems, setProblems] = useState<string[]>([]);

  const reset = () => {
    setFile(null);
    setPlan(null);
    setProblems([]);
  };

  const check = async (chosen: File) => {
    reset();
    setFile(chosen);
    try {
      setPlan(await writes.importFile.mutateAsync({ file: chosen, dryRun: true }));
    } catch (error) {
      if (isApiError(error) && error.fieldErrors.length > 0) {
        setProblems(
          error.fieldErrors.map((fieldError) =>
            featureProblem(fieldError.field, fieldErrorText(fieldError, t), t),
          ),
        );
      } else {
        setProblems([errorText(error, t)]);
      }
    }
  };

  const importAll = async () => {
    if (!file) {
      return;
    }
    try {
      const done = await writes.importFile.mutateAsync({ file, dryRun: false });
      void message.success(
        t("map:areas.import.done", { created: done.created, updated: done.updated }),
      );
      reset();
      onClose();
    } catch (error) {
      void message.error(errorText(error, t));
    }
  };

  const close = () => {
    reset();
    onClose();
  };

  return (
    <Modal
      open={open}
      title={t("map:areas.import.title")}
      width={760}
      onCancel={close}
      destroyOnHidden
      footer={
        <Flex justify="flex-end" gap={8}>
          <Button onClick={close}>{t("list:form.cancel")}</Button>
          <Button
            type="primary"
            disabled={!plan}
            loading={writes.importFile.isPending && plan !== null}
            onClick={() => void importAll()}
          >
            {t("map:areas.import.submit")}
          </Button>
        </Flex>
      }
    >
      <Flex vertical gap={12}>
        <Typography.Text type="secondary">{t("map:areas.import.intro")}</Typography.Text>
        <Flex align="center" gap={8} wrap>
          <Upload
            accept={GEOJSON_ACCEPT}
            maxCount={1}
            showUploadList={false}
            beforeUpload={(chosen) => {
              void check(chosen);
              return false; // checked by the server, not uploaded by antd
            }}
          >
            <Button icon={<UploadOutlined />} loading={writes.importFile.isPending && !plan}>
              {t("map:areas.import.choose")}
            </Button>
          </Upload>
          {file && <Typography.Text>{file.name}</Typography.Text>}
        </Flex>
        {problems.length > 0 && (
          <Alert
            type="error"
            showIcon
            message={t("map:areas.import.invalid")}
            description={
              <ul style={{ margin: 0, paddingInlineStart: 18 }}>
                {problems.map((problem) => (
                  <li key={problem}>{problem}</li>
                ))}
              </ul>
            }
          />
        )}
        {plan && (
          <>
            <Alert
              type="success"
              showIcon
              message={t("map:areas.import.ready", {
                created: plan.created,
                updated: plan.updated,
              })}
            />
            <AreaPlan items={plan.items} region={region} />
          </>
        )}
      </Flex>
    </Modal>
  );
}
