// A passenger's details (FR-PAX-02/03): profile, contact data masked, a "Show contact
// details" button for users with pii.reveal (each reveal is audited by the server), the call
// history and the inquiries (FR-PAX-03). The revealed values live only in this drawer's state: closing it or opening
// another passenger hides them again.
import { EyeOutlined } from "@ant-design/icons";
import { App as AntApp, Alert, Button, Descriptions, Drawer, Flex, Typography } from "antd";
import { useMemo, useState } from "react";

import { useRevealContact } from "../../api/queries";
import type { Passenger, PassengerContact, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { errorText } from "../../components/list/fieldErrors";
import { StatusChip } from "../../components/list/StatusChip";
import { EMPTY_VALUE, formatContextFor, formatDateTime, formatPhone } from "../../format";
import { useT } from "../../i18n/useT";
import { PassengerCalls } from "./PassengerCalls";
import { PassengerInquiries } from "./PassengerInquiries";
import { PASSENGER_TONE } from "./passengerText";

interface PassengerDrawerProps {
  open: boolean;
  /** The passenger shown; kept while the drawer closes. */
  passenger: Passenger | null;
  region: Region;
  onClose: () => void;
}

export function PassengerDrawer({ open, passenger, region, onClose }: PassengerDrawerProps) {
  const { t } = useT();
  return (
    <Drawer
      open={open}
      width={720}
      onClose={onClose}
      destroyOnHidden
      title={
        passenger && (
          <Flex gap={8} align="center" wrap>
            {t("passengers:title", { id: passenger.public_id })}
            <StatusChip tone={PASSENGER_TONE[passenger.status ?? "active"]}>
              {t(`passengers:status.${passenger.status ?? "active"}`)}
            </StatusChip>
          </Flex>
        )
      }
    >
      {/* Keyed by passenger: a revealed contact never carries over to another passenger. */}
      {passenger && <PassengerDetails key={passenger.id} passenger={passenger} region={region} />}
    </Drawer>
  );
}

function PassengerDetails({ passenger, region }: { passenger: Passenger; region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const { message } = AntApp.useApp();
  const reveal = useRevealContact(region.id);
  const [contact, setContact] = useState<PassengerContact | null>(null);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const canReveal =
    user.permissions.includes("pii.reveal") && Boolean(passenger.email || passenger.phone);

  const show = async () => {
    try {
      setContact(await reveal.mutateAsync(passenger.id));
    } catch (error) {
      void message.error(errorText(error, t));
    }
  };

  const email = contact ? contact.email : passenger.email;
  const phone = contact ? contact.phone : passenger.phone;
  return (
    <Flex vertical gap={16}>
      <Descriptions size="small" column={2} bordered>
        <Descriptions.Item label={t("passengers:field.publicId")}>
          {passenger.public_id}
        </Descriptions.Item>
        <Descriptions.Item label={t("passengers:field.nickname")}>
          {passenger.nickname}
        </Descriptions.Item>
        <Descriptions.Item label={t("passengers:field.signupType")}>
          {t(`passengers:signupType.${passenger.signup_type}`)}
        </Descriptions.Item>
        <Descriptions.Item label={t("passengers:field.signedUpAt")}>
          {formatDateTime(passenger.signed_up_at, ctx)}
        </Descriptions.Item>
        <Descriptions.Item label={t("passengers:field.minor")}>
          {t(passenger.is_minor ? "passengers:minor.yes" : "passengers:minor.no")}
        </Descriptions.Item>
        <Descriptions.Item label={t("passengers:field.status")}>
          {t(`passengers:status.${passenger.status ?? "active"}`)}
        </Descriptions.Item>
        <Descriptions.Item label={t("passengers:field.email")}>
          {email ?? EMPTY_VALUE}
        </Descriptions.Item>
        <Descriptions.Item label={t("passengers:field.phone")}>
          {phone ? formatPhone(phone, ctx) : EMPTY_VALUE}
        </Descriptions.Item>
      </Descriptions>
      {canReveal &&
        (contact ? (
          <Alert type="info" showIcon message={t("passengers:contact.shown")} />
        ) : (
          <Flex gap={12} align="center" wrap>
            <Button icon={<EyeOutlined />} loading={reveal.isPending} onClick={() => void show()}>
              {t("passengers:contact.reveal")}
            </Button>
            <Typography.Text type="secondary">{t("passengers:contact.auditNote")}</Typography.Text>
          </Flex>
        ))}
      <Typography.Title level={5} style={{ margin: 0 }}>
        {t("passengers:calls.title")}
      </Typography.Title>
      <PassengerCalls region={region} passengerId={passenger.id} />
      <Typography.Title level={5} style={{ margin: 0 }}>
        {t("passengers:inquiries.title")}
      </Typography.Title>
      <PassengerInquiries region={region} passengerId={passenger.id} />
    </Flex>
  );
}
