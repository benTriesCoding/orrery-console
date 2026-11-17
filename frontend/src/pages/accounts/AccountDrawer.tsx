// The account drawer (FR-LIST-05/06, FR-USER-02): the Register form (username, temporary
// password, details) or an account's details with its form, Reset password and Activate /
// Deactivate. Which fields show follows the role (accountForm.ts); the operator list is the
// chosen region's. Your own account is shown without its role, status and reset actions
// (D-133/D-134). Users without accounts.edit see the drawer read-only.
import { App as AntApp, Button, Flex, Form, Input, Select } from "antd";
import { useState } from "react";

import { useAccountWrites, useOperators } from "../../api/queries";
import type { AdminAccount, Region } from "../../api/types";
import { errorText } from "../../components/list/fieldErrors";
import { FormDrawer } from "../../components/list/FormDrawer";
import { StatusChip } from "../../components/list/StatusChip";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import {
  accountRules,
  type AccountFormValues,
  accountValues,
  ACCOUNT_TONE,
  changedAccountFields,
  DETAIL_FIELDS,
  LOCALES,
  NEW_ACCOUNT_FIELDS,
  newAccountValues,
  ROLES,
  toAccountIn,
  valuesForRole,
} from "./accountForm";
import { ResetPasswordDialog } from "./ResetPasswordDialog";

/** Active or Inactive, plus Locked and "Must change password" when they apply. */
export function AccountStatusChips({ account }: { account: AdminAccount }) {
  const { t } = useT();
  const status = account.is_active ? "active" : "inactive";
  return (
    <Flex gap={4} wrap>
      <StatusChip tone={ACCOUNT_TONE[status]}>{t(`accounts:status.${status}`)}</StatusChip>
      {account.is_locked && <StatusChip tone="negative">{t("accounts:status.locked")}</StatusChip>}
      {account.must_change_password && (
        <StatusChip tone="caution">{t("accounts:status.mustChange")}</StatusChip>
      )}
    </Flex>
  );
}

interface AccountDrawerProps {
  open: boolean;
  /** The account shown; null = a new one (Register). */
  account: AdminAccount | null;
  /** Every region the user may choose (admins: all). */
  regions: Region[];
  /** The region the user is working in: a new account starts there. */
  currentRegionId: string | undefined;
  /** The logged-in user's own ID: their own account cannot change role, status or password. */
  ownId: string;
  /** May save and change status or password (accounts.edit, or accounts.create for new). */
  canEdit: boolean;
  /** A status change or reset succeeded: the drawer now shows this version of the account. */
  onChanged: (account: AdminAccount) => void;
  onClose: () => void;
}

export function AccountDrawer({
  open,
  account,
  regions,
  currentRegionId,
  ownId,
  canEdit,
  onChanged,
  onClose,
}: AccountDrawerProps) {
  const { t, i18n } = useT();
  const { message, modal } = AntApp.useApp();
  const [form] = Form.useForm<AccountFormValues>();
  const writes = useAccountWrites();
  const [resetting, setResetting] = useState<AdminAccount | null>(null);
  const role = Form.useWatch("role", form);
  const regionIds = Form.useWatch("region_ids", form);
  const operatorRegion = role === "operator" ? regionIds?.[0] : undefined;
  const operators = useOperators(operatorRegion);
  const rules = accountRules(t, role);
  const own = account?.id === ownId;

  const save = async (values: AccountFormValues) => {
    if (!account) {
      await writes.create.mutateAsync(toAccountIn(values));
      return;
    }
    const body = changedAccountFields(account, values);
    if (Object.keys(body).length > 0) {
      await writes.update.mutateAsync({ id: account.id, body });
    }
  };

  const setActive = (current: AdminAccount, active: boolean) => {
    const run = async () => {
      try {
        const updated = await writes.setActive.mutateAsync({ id: current.id, active });
        const status = t(`accounts:status.${updated.is_active ? "active" : "inactive"}`);
        void message.success(t("accounts:statusChanged", { name: updated.display_name, status }));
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
      title: t("accounts:deactivateTitle", { name: current.display_name }),
      content: t("accounts:deactivateText"),
      okText: t("accounts:action.deactivate"),
      okButtonProps: { danger: true },
      cancelText: t("list:form.cancel"),
      onOk: run,
    });
  };

  const actions =
    account && canEdit && !own ? (
      <Flex gap={8}>
        <Button size="small" onClick={() => setResetting(account)}>
          {t("accounts:action.resetPassword")}
        </Button>
        <Button
          size="small"
          danger={account.is_active}
          loading={writes.setActive.isPending}
          onClick={() => setActive(account, !account.is_active)}
        >
          {t(account.is_active ? "accounts:action.deactivate" : "accounts:action.activate")}
        </Button>
      </Flex>
    ) : null;

  const title = account ? (
    <Flex gap={8} align="center" wrap>
      {t("accounts:title", { name: account.display_name })}
      <AccountStatusChips account={account} />
    </Flex>
  ) : (
    t("accounts:newTitle")
  );

  const regionOptions = regions.map((region) => ({
    value: region.id,
    label: localizedText(region.name, i18n.language, region.default_locale),
  }));

  return (
    <>
      <FormDrawer<AccountFormValues>
        open={open}
        title={title}
        form={form}
        initialValues={account ? accountValues(account) : newAccountValues(currentRegionId)}
        fields={account ? DETAIL_FIELDS : NEW_ACCOUNT_FIELDS}
        onSubmit={save}
        onValuesChange={(changed, all) => {
          if (changed.role !== undefined) {
            form.setFieldsValue(valuesForRole(all));
          } else if (changed.region_ids !== undefined && all.role === "operator") {
            form.setFieldValue("affiliation_operator_id", null); // the old region's operator
          }
        }}
        onClose={onClose}
        readOnly={!canEdit}
        headerActions={actions}
      >
        {account ? (
          <Form.Item label={t("accounts:field.username")} htmlFor="account_username">
            <Input id="account_username" value={account.username} disabled />
          </Form.Item>
        ) : (
          <>
            <Form.Item
              name="username"
              label={t("accounts:field.username")}
              rules={rules.username}
              extra={t("accounts:usernameHint")}
            >
              <Input maxLength={40} autoComplete="off" />
            </Form.Item>
            <Form.Item
              name="password"
              label={t("accounts:field.password")}
              rules={rules.password}
              extra={t("accounts:passwordHint")}
            >
              <Input.Password maxLength={128} autoComplete="new-password" />
            </Form.Item>
            <Form.Item
              name="password_confirm"
              label={t("accounts:field.passwordConfirm")}
              dependencies={["password"]}
              rules={rules.password_confirm}
            >
              <Input.Password maxLength={128} autoComplete="new-password" />
            </Form.Item>
          </>
        )}
        <Form.Item
          name="display_name"
          label={t("accounts:field.displayName")}
          rules={rules.display_name}
        >
          <Input maxLength={60} />
        </Form.Item>
        <Form.Item
          name="role"
          label={t("accounts:field.role")}
          rules={rules.role}
          extra={own && canEdit ? t("accounts:ownAccountHint") : undefined}
        >
          <Select
            disabled={own}
            options={ROLES.map((value) => ({ value, label: t(`shell:role.${value}`) }))}
          />
        </Form.Item>
        {role === "admin" ? (
          <Form.Item label={t("accounts:field.regions")} htmlFor="account_all_regions">
            <Input id="account_all_regions" value={t("accounts:allRegions")} disabled />
          </Form.Item>
        ) : (
          <Form.Item
            name="region_ids"
            label={t(role === "operator" ? "accounts:field.region" : "accounts:field.regions")}
            rules={rules.region_ids}
            // An operator account has one region: a single choice, kept as a list of one.
            getValueProps={(value: string[] | undefined) =>
              role === "operator" ? { value: value?.[0] } : { value }
            }
            normalize={(value: string | string[] | undefined) =>
              Array.isArray(value) ? value : value ? [value] : []
            }
          >
            <Select
              mode={role === "operator" ? undefined : "multiple"}
              options={regionOptions}
              optionFilterProp="label"
            />
          </Form.Item>
        )}
        {role === "operator" && (
          <Form.Item
            name="affiliation_operator_id"
            label={t("accounts:field.operator")}
            rules={rules.affiliation_operator_id}
          >
            <Select
              loading={operators.isFetching}
              options={(operators.data?.items ?? []).map((operator) => ({
                value: operator.id,
                label: operator.name,
              }))}
            />
          </Form.Item>
        )}
        <Form.Item name="locale" label={t("accounts:field.language")} rules={rules.locale}>
          <Select
            options={LOCALES.map((value) => ({ value, label: t(`shell:language.${value}`) }))}
          />
        </Form.Item>
      </FormDrawer>
      <ResetPasswordDialog
        account={resetting}
        onDone={(updated) => {
          setResetting(null);
          onChanged(updated);
        }}
        onClose={() => setResetting(null)}
      />
    </>
  );
}
