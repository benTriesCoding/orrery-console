// One inquiry (FR-CS-04): when it came in, from whom, its type, question and message, and the
// answer editor (plain text, at most 2,000 characters). Saving records who answered and when;
// saving again replaces the answer. Users without customer_center.edit (or with a provider that
// cannot store answers) read it without the editor.
import { Descriptions, Flex, Form, Input, Typography } from "antd";
import { useMemo } from "react";
import { Link } from "react-router";

import { useAnswerInquiry } from "../../api/queries";
import type { Inquiry, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { FormDrawer } from "../../components/list/FormDrawer";
import { EMPTY_VALUE, formatContextFor, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";
import { passengerLink } from "../passengers/links";
import { InquiryStatusChip } from "./InquiryStatusChip";

const MAX_ANSWER = 2000;

interface AnswerValues {
  answer: string;
}

interface InquiryDrawerProps {
  open: boolean;
  /** The inquiry shown; kept while the drawer closes. */
  inquiry: Inquiry | null;
  region: Region;
  canAnswer: boolean;
  onClose: () => void;
}

export function InquiryDrawer({ open, inquiry, region, canAnswer, onClose }: InquiryDrawerProps) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const [form] = Form.useForm<AnswerValues>();
  const save = useAnswerInquiry(region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);

  const submit = async (values: AnswerValues) => {
    if (inquiry) {
      await save.mutateAsync({ id: inquiry.id, answer: values.answer.trim() });
    }
  };

  const passenger = inquiry?.passenger_public_id;
  return (
    <FormDrawer<AnswerValues>
      open={open}
      width={600}
      title={
        inquiry && (
          <Flex gap={8} align="center" wrap>
            {t("support:inquiry.detailTitle", { passenger: passenger ?? "" })}
            <InquiryStatusChip status={inquiry.status ?? "pending"} />
          </Flex>
        )
      }
      form={form}
      initialValues={{ answer: inquiry?.answer ?? "" }}
      fields={["answer"]}
      onSubmit={submit}
      onClose={onClose}
      readOnly={!canAnswer}
      submitLabel={t("support:inquiry.saveAnswer")}
    >
      {inquiry && (
        <Flex vertical gap={16} style={{ marginBottom: 16 }}>
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label={t("support:inquiry.field.receivedAt")}>
              {formatDateTime(inquiry.created_at, ctx)}
            </Descriptions.Item>
            <Descriptions.Item label={t("support:inquiry.field.passengerId")}>
              {passenger && user.permissions.includes("passengers.view") ? (
                <Link to={passengerLink(passenger)}>{passenger}</Link>
              ) : (
                (passenger ?? EMPTY_VALUE)
              )}
              {inquiry.passenger_nickname && ` · ${inquiry.passenger_nickname}`}
            </Descriptions.Item>
            <Descriptions.Item label={t("support:inquiry.field.type")}>
              {t(`support:inquiry.type.${inquiry.type}`)}
            </Descriptions.Item>
            {inquiry.answered_at && (
              <Descriptions.Item label={t("support:inquiry.field.answeredBy")}>
                {`${inquiry.answered_by_name ?? EMPTY_VALUE} · ${formatDateTime(inquiry.answered_at, ctx)}`}
              </Descriptions.Item>
            )}
          </Descriptions>
          <div>
            <Typography.Title level={5} style={{ marginTop: 0 }}>
              {inquiry.title}
            </Typography.Title>
            <Typography.Paragraph style={{ whiteSpace: "pre-wrap", marginBottom: 0 }}>
              {inquiry.body}
            </Typography.Paragraph>
          </div>
        </Flex>
      )}
      <Form.Item
        name="answer"
        label={t("support:inquiry.field.answer")}
        extra={canAnswer ? t("support:inquiry.answerHint") : undefined}
        rules={[
          { required: true, whitespace: true, message: t("errors:field.missing") },
          {
            max: MAX_ANSWER,
            message: t("errors:field.string_too_long", { max_length: MAX_ANSWER }),
          },
        ]}
      >
        <Input.TextArea rows={6} maxLength={MAX_ANSWER} showCount />
      </Form.Item>
    </FormDrawer>
  );
}
