// Login page (FR-AUTH-01, Appendix A "/login"). Every failure shows the same generic message,
// so the page never reveals whether a username exists. The password is never trimmed and is
// cleared after a failed attempt. The language can be switched before logging in.
// After login the user goes back to the page they asked for (or the home page).
import { LockOutlined, UserOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Flex, Form, Input, theme, Typography } from "antd";
import { useState } from "react";
import { Navigate, useLocation } from "react-router";

import { isApiError } from "../../api/problem";
import { useAuth } from "../../auth/authContext";
import type { LoginRedirectState } from "../../auth/RequireAuth";
import { BrandMark } from "../../components/BrandMark";
import { LanguageSwitcher } from "../../components/LanguageSwitcher";
import { ErrorState } from "../../components/states/ErrorState";
import { LoadingState } from "../../components/states/LoadingState";
import { useT } from "../../i18n/useT";

interface LoginValues {
  username: string;
  password: string;
}

export function LoginPage() {
  const { t } = useT();
  const { token } = theme.useToken();
  const { state, login, retry } = useAuth();
  const location = useLocation();
  const [form] = Form.useForm<LoginValues>();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const from = (location.state as LoginRedirectState | null)?.from ?? "/";

  const expired = state.status === "anonymous" && state.reason === "expired";
  const errorKind = error ? (isApiError(error) ? error.kind : "http") : null;

  async function submit(values: LoginValues) {
    setError(null);
    setSubmitting(true);
    try {
      await login(values.username.trim(), values.password);
    } catch (caught) {
      setError(caught);
      setSubmitting(false);
      form.setFieldValue("password", "");
    }
  }

  if (state.status === "authenticated") {
    return <Navigate to={from} replace />;
  }
  if (state.status === "checking") {
    return <LoadingState fullPage />;
  }
  if (state.status === "error") {
    return <ErrorState fullPage error={state.error} onRetry={retry} />;
  }

  return (
    <Flex
      vertical
      align="center"
      justify="center"
      style={{ minHeight: "100vh", padding: 16, background: token.colorBgLayout }}
    >
      <Flex justify="flex-end" style={{ width: "100%", maxWidth: 400, marginBottom: 12 }}>
        <LanguageSwitcher />
      </Flex>
      <Card style={{ width: "100%", maxWidth: 400 }}>
        <Flex vertical align="center" gap={8} style={{ marginBottom: 24 }}>
          <BrandMark size={22} />
          <Typography.Title level={4} style={{ margin: 0 }}>
            {t("auth:login.title")}
          </Typography.Title>
        </Flex>
        {expired && !errorKind && (
          <Alert
            type="info"
            showIcon
            message={t("auth:session.expired")}
            style={{ marginBottom: 16 }}
          />
        )}
        {errorKind && (
          <Alert
            type="error"
            showIcon
            role="alert"
            message={t(`errors:kind.${errorKind}`)}
            style={{ marginBottom: 16 }}
          />
        )}
        <Form<LoginValues>
          form={form}
          layout="vertical"
          requiredMark={false}
          onFinish={(values) => void submit(values)}
        >
          <Form.Item
            name="username"
            label={t("auth:login.username")}
            rules={[
              { required: true, whitespace: true, message: t("auth:login.usernameRequired") },
            ]}
          >
            <Input prefix={<UserOutlined />} autoComplete="username" autoFocus />
          </Form.Item>
          <Form.Item
            name="password"
            label={t("auth:login.password")}
            rules={[{ required: true, message: t("auth:login.passwordRequired") }]}
          >
            <Input.Password prefix={<LockOutlined />} autoComplete="current-password" />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={submitting}>
            {t("auth:login.submit")}
          </Button>
        </Form>
      </Card>
    </Flex>
  );
}
