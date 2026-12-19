import ReactMarkdown from "react-markdown";

const SAFE_URL_PROTOCOLS = new Set(["http:", "https:", "mailto:"]);

export function safeMarkdownUrl(url) {
  if (!url) return "";
  const trimmed = String(url).trim();
  if (trimmed.startsWith("/") || trimmed.startsWith("#")) {
    return trimmed;
  }
  try {
    const parsed = new URL(trimmed, "https://contextly.local");
    return SAFE_URL_PROTOCOLS.has(parsed.protocol) ? trimmed : "";
  } catch {
    return "";
  }
}

export function SafeMarkdown({ children, remarkPlugins }) {
  return (
    <ReactMarkdown
      remarkPlugins={remarkPlugins}
      disallowedElements={["img"]}
      unwrapDisallowed
      urlTransform={safeMarkdownUrl}
    >
      {children}
    </ReactMarkdown>
  );
}
