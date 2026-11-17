// The rich-text editor for app content (FR-APP-03), built on TipTap (ProseMirror; D-148).
// Loaded only when a form needs it (RichTextField), so the main bundle stays the same size.
//
// It offers exactly the formatting the server keeps (D-146): bold, italic, underline, strike,
// two heading levels, bulleted and numbered lists, quotes, dividers and links (https, http or
// mailto), plus undo and redo. ProseMirror's schema drops anything else when content loads, so
// the read-only view (editable = false) also shows a body only through these elements and never
// injects HTML into the page.
import {
  BoldOutlined,
  ItalicOutlined,
  LineOutlined,
  LinkOutlined,
  OrderedListOutlined,
  RedoOutlined,
  StrikethroughOutlined,
  UnderlineOutlined,
  UndoOutlined,
  UnorderedListOutlined,
} from "@ant-design/icons";
import { EditorContent, type Editor, useEditor, useEditorState } from "@tiptap/react";
import { StarterKit } from "@tiptap/starter-kit";
import { Button, Divider, Flex, Form, Input, Modal, theme, Tooltip } from "antd";
import { type CSSProperties, type ReactNode, useEffect, useState } from "react";

import { useT } from "../../i18n/useT";
import { isAllowedLink } from "./richText";
import "./richText.css";

export interface RichTextEditorProps {
  value?: string;
  onChange?: (html: string) => void;
  editable: boolean;
  /** The accessible name of the editing area (the form label). */
  label: string;
  id?: string;
  invalid?: boolean;
}

const LINK_REL = "noopener noreferrer nofollow";
const HAS_SCHEME = /^[a-z][a-z0-9+.-]*:/i;

// One list for every editor; TipTap builds each editor's own state from it.
const EXTENSIONS = [
  StarterKit.configure({
    heading: { levels: [2, 3] },
    code: false,
    codeBlock: false,
    link: {
      openOnClick: false,
      autolink: true,
      defaultProtocol: "https",
      HTMLAttributes: { rel: LINK_REL, target: null },
      // Typed addresses without a scheme ("www.example.com") get https://; any scheme other
      // than https, http or mailto is refused, as on the server.
      isAllowedUri: (url, { defaultValidate }) =>
        defaultValidate(url) && (isAllowedLink(url) || !HAS_SCHEME.test(url)),
    },
  }),
];

interface ToolButtonProps {
  label: string;
  icon: ReactNode;
  active?: boolean;
  disabled?: boolean;
  onClick: () => void;
}

function ToolButton({ label, icon, active = false, disabled = false, onClick }: ToolButtonProps) {
  return (
    <Tooltip title={label} mouseEnterDelay={0.4}>
      <Button
        type={active ? "primary" : "text"}
        ghost={active}
        size="small"
        icon={icon}
        aria-label={label}
        aria-pressed={active}
        disabled={disabled}
        // Keep the editor's selection: a click on the toolbar must not move the focus first.
        onMouseDown={(event) => event.preventDefault()}
        onClick={onClick}
      />
    </Tooltip>
  );
}

function Glyph({ children }: { children: string }) {
  return (
    <span aria-hidden style={{ fontWeight: 600, fontSize: 12 }}>
      {children}
    </span>
  );
}

function Toolbar({ editor, onLink }: { editor: Editor; onLink: () => void }) {
  const { t } = useT();
  const state = useEditorState({
    editor,
    selector: ({ editor: current }) => ({
      bold: current.isActive("bold"),
      italic: current.isActive("italic"),
      underline: current.isActive("underline"),
      strike: current.isActive("strike"),
      heading2: current.isActive("heading", { level: 2 }),
      heading3: current.isActive("heading", { level: 3 }),
      bulletList: current.isActive("bulletList"),
      orderedList: current.isActive("orderedList"),
      blockquote: current.isActive("blockquote"),
      link: current.isActive("link"),
      canUndo: current.can().undo(),
      canRedo: current.can().redo(),
    }),
  });
  const run = () => editor.chain().focus();

  return (
    <Flex
      role="toolbar"
      aria-label={t("content:editor.toolbar")}
      gap={2}
      wrap
      align="center"
      className="rich-text-toolbar"
    >
      <ToolButton
        label={t("content:editor.bold")}
        icon={<BoldOutlined />}
        active={state.bold}
        onClick={() => run().toggleBold().run()}
      />
      <ToolButton
        label={t("content:editor.italic")}
        icon={<ItalicOutlined />}
        active={state.italic}
        onClick={() => run().toggleItalic().run()}
      />
      <ToolButton
        label={t("content:editor.underline")}
        icon={<UnderlineOutlined />}
        active={state.underline}
        onClick={() => run().toggleUnderline().run()}
      />
      <ToolButton
        label={t("content:editor.strike")}
        icon={<StrikethroughOutlined />}
        active={state.strike}
        onClick={() => run().toggleStrike().run()}
      />
      <Divider type="vertical" />
      <ToolButton
        label={t("content:editor.heading2")}
        icon={<Glyph>H2</Glyph>}
        active={state.heading2}
        onClick={() => run().toggleHeading({ level: 2 }).run()}
      />
      <ToolButton
        label={t("content:editor.heading3")}
        icon={<Glyph>H3</Glyph>}
        active={state.heading3}
        onClick={() => run().toggleHeading({ level: 3 }).run()}
      />
      <ToolButton
        label={t("content:editor.bulletList")}
        icon={<UnorderedListOutlined />}
        active={state.bulletList}
        onClick={() => run().toggleBulletList().run()}
      />
      <ToolButton
        label={t("content:editor.orderedList")}
        icon={<OrderedListOutlined />}
        active={state.orderedList}
        onClick={() => run().toggleOrderedList().run()}
      />
      <ToolButton
        label={t("content:editor.blockquote")}
        icon={<Glyph>“</Glyph>}
        active={state.blockquote}
        onClick={() => run().toggleBlockquote().run()}
      />
      <ToolButton
        label={t("content:editor.horizontalRule")}
        icon={<LineOutlined />}
        onClick={() => run().setHorizontalRule().run()}
      />
      <ToolButton
        label={t("content:editor.link")}
        icon={<LinkOutlined />}
        active={state.link}
        onClick={onLink}
      />
      <Divider type="vertical" />
      <ToolButton
        label={t("content:editor.undo")}
        icon={<UndoOutlined />}
        disabled={!state.canUndo}
        onClick={() => run().undo().run()}
      />
      <ToolButton
        label={t("content:editor.redo")}
        icon={<RedoOutlined />}
        disabled={!state.canRedo}
        onClick={() => run().redo().run()}
      />
    </Flex>
  );
}

/** Asks for a link's address (no browser prompt): Apply sets it, Remove link takes it off. */
function LinkDialog({ editor, onClose }: { editor: Editor; onClose: () => void }) {
  const { t } = useT();
  const current = (editor.getAttributes("link").href as string | undefined) ?? "";
  const [address, setAddress] = useState(current);
  const [error, setError] = useState(false);

  const apply = () => {
    const href = address.trim();
    if (!isAllowedLink(href)) {
      setError(true);
      return;
    }
    editor.chain().focus().extendMarkRange("link").setLink({ href }).run();
    onClose();
  };
  const remove = () => {
    editor.chain().focus().extendMarkRange("link").unsetLink().run();
    onClose();
  };

  return (
    <Modal
      open
      title={t("content:editor.linkTitle")}
      onCancel={onClose}
      destroyOnHidden
      footer={
        <Flex justify="flex-end" gap={8}>
          {current && <Button onClick={remove}>{t("content:editor.linkRemove")}</Button>}
          <Button onClick={onClose}>{t("list:form.cancel")}</Button>
          <Button type="primary" onClick={apply}>
            {t("content:editor.linkApply")}
          </Button>
        </Flex>
      }
    >
      <Form layout="vertical" onFinish={apply}>
        <Form.Item
          label={t("content:editor.linkUrl")}
          htmlFor="rich-text-link"
          validateStatus={error ? "error" : undefined}
          help={error ? t("content:editor.linkInvalid") : undefined}
        >
          <Input
            id="rich-text-link"
            autoFocus
            value={address}
            inputMode="url"
            placeholder="https://"
            onChange={(event) => {
              setAddress(event.target.value);
              setError(false);
            }}
            onPressEnter={(event) => {
              event.preventDefault();
              apply();
            }}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export default function RichTextEditor({
  value,
  onChange,
  editable,
  label,
  id,
  invalid = false,
}: RichTextEditorProps) {
  const { token } = theme.useToken();
  const [linking, setLinking] = useState(false);
  const editor = useEditor({
    extensions: EXTENSIONS,
    content: value ?? "",
    editable,
    editorProps: {
      attributes: {
        ...(id ? { id } : {}),
        role: "textbox",
        "aria-multiline": "true",
        "aria-label": label,
        "aria-readonly": editable ? "false" : "true",
        class: "rich-text-content",
      },
    },
    onUpdate: ({ editor: current }) => onChange?.(current.getHTML()),
  });

  // The form sets the stored body after the editor started (the drawer opens, then fills in);
  // load it without reporting a change, so an untouched form stays unchanged.
  // React may unmount and remount the editor (StrictMode, a closing drawer): a destroyed editor
  // has no schema left, so it is skipped.
  useEffect(() => {
    if (editor && !editor.isDestroyed && (value ?? "") !== editor.getHTML()) {
      editor.commands.setContent(value ?? "", { emitUpdate: false });
    }
  }, [editor, value]);

  useEffect(() => {
    if (editor && !editor.isDestroyed) {
      editor.setEditable(editable, false);
    }
  }, [editor, editable]);

  const borderColor = invalid ? token.colorError : token.colorBorder;
  return (
    <div
      className="rich-text"
      style={
        {
          border: `1px solid ${borderColor}`,
          borderRadius: token.borderRadius,
          background: editable ? token.colorBgContainer : token.colorBgContainerDisabled,
          "--rich-text-link": token.colorLink,
          "--rich-text-quote": token.colorBorder,
          "--rich-text-muted": token.colorTextSecondary,
        } as CSSProperties
      }
    >
      {editable && editor && (
        <div style={{ borderBottom: `1px solid ${token.colorBorderSecondary}`, padding: 4 }}>
          <Toolbar editor={editor} onLink={() => setLinking(true)} />
        </div>
      )}
      <EditorContent editor={editor} />
      {linking && editor && <LinkDialog editor={editor} onClose={() => setLinking(false)} />}
    </div>
  );
}
