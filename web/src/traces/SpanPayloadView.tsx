import { Badge } from "@/ui/ui";
import {
  isMediaRef,
  messagesOf,
  parsedJson,
  ROLE_TONE,
  SETTING_KEYS,
  type TraceAny,
} from "./traceFormatters";

function ReadableMessage({ message }: { message: TraceAny }) {
  const kind = message.role || message.type || "message";
  if (message.type === "reasoning") return null;
  let body = message.content;
  let title = kind;
  if (message.type === "function_call") {
    title = `tool call · ${message.name}`;
    body = parsedJson(message.arguments) ?? message.arguments;
  } else if (message.type === "function_call_output") {
    title = "tool result";
    body = parsedJson(message.output) ?? message.output;
  } else if (Array.isArray(body)) {
    body = body
      .map((part: TraceAny) => {
        if (typeof part === "string") return part;
        if (part?.type === "image_url" || part?.type === "input_image") return "[image]";
        return part?.text ?? JSON.stringify(part);
      })
      .join("\n");
  }
  const calls: TraceAny[] = message.tool_calls || [];
  const badge = (
    <Badge tone={ROLE_TONE[message.type] || ROLE_TONE[kind] || "neutral"}>{title}</Badge>
  );
  const hasBody = body !== null && body !== undefined && body !== "";
  if (kind === "system" && typeof body === "string" && body.length > 300) {
    return (
      <details className="rounded-control border border-rule bg-raised p-3" dir="ltr">
        <summary className="cursor-pointer flex items-center gap-2 min-w-0">
          {badge}
          <span className="text-xs text-muted truncate" dir="auto">
            {body.slice(0, 120)}
          </span>
        </summary>
        <div className="mt-2">
          <ReadableValue value={body} depth={1} />
        </div>
      </details>
    );
  }
  return (
    <div className="rounded-control border border-rule bg-raised p-3 space-y-2" dir="ltr">
      <div>{badge}</div>
      {hasBody && <ReadableValue value={body} depth={1} />}
      {calls.map((call, idx) => (
        <div key={call.id || idx} className="space-y-1">
          <Badge tone="warning">tool call · {call.function?.name || call.name || "tool"}</Badge>
          <ReadableValue
            value={parsedJson(call.function?.arguments) ?? call.function?.arguments}
            depth={1}
          />
        </div>
      ))}
    </div>
  );
}

function ReadableValue({ value, depth = 0 }: { value: TraceAny; depth?: number }) {
  if (depth > 10) {
    return (
      <pre className="text-xs whitespace-pre-wrap break-words num text-ink">
        {JSON.stringify(value, null, 2)}
      </pre>
    );
  }
  const asJson = parsedJson(value);
  if (asJson !== null) return <ReadableValue value={asJson} depth={depth + 1} />;
  if (value === null || value === undefined || value === "")
    return <span className="text-xs text-faint">—</span>;
  if (typeof value !== "object") {
    return (
      <div
        className="whitespace-pre-wrap break-words text-[13px] text-ink leading-relaxed"
        dir="auto"
        style={{ unicodeBidi: "plaintext" }}
      >
        {String(value)}
      </div>
    );
  }
  if (isMediaRef(value)) {
    return (
      <span className="text-xs text-muted num" dir="ltr">
        [{value.type} · {value.bytes ?? 0} bytes]
      </span>
    );
  }

  const messages = depth <= 1 ? messagesOf(value) : null;
  if (messages) {
    const settings = SETTING_KEYS.filter(
      (key) => value[key] !== undefined && typeof value[key] !== "object",
    );
    const tools = (value.tools || [])
      .map((tool: TraceAny) => tool?.name || tool?.function?.name)
      .filter(Boolean);
    const usage =
      value.usage && typeof value.usage === "object"
        ? Object.entries(value.usage).filter(([, n]) => typeof n === "number")
        : [];
    return (
      <div className="space-y-2">
        {(settings.length > 0 || tools.length > 0 || usage.length > 0) && (
          <div className="flex flex-wrap gap-1.5 num" dir="ltr">
            {settings.map((key) => (
              <Badge key={key} tone="neutral">
                {key}: {String(value[key])}
              </Badge>
            ))}
            {tools.length > 0 && <Badge tone="neutral">tools: {tools.join(", ")}</Badge>}
            {usage.map(([key, n]) => (
              <Badge key={key} tone="neutral">
                {key}: {String(n)}
              </Badge>
            ))}
          </div>
        )}
        {messages.map((message, index) => (
          <ReadableMessage key={index} message={message} />
        ))}
      </div>
    );
  }

  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-xs text-faint">—</span>;
    if (value.every((item) => item === null || typeof item !== "object")) {
      return (
        <span className="text-[13px] text-ink" dir="auto">
          {value.join("، ")}
        </span>
      );
    }
    return (
      <ol className="space-y-2">
        {value.map((item, index) => (
          <li key={index} className="ps-3 border-s-2 border-rule">
            <ReadableValue value={item} depth={depth + 1} />
          </li>
        ))}
      </ol>
    );
  }

  const entries = Object.entries(value);
  if (entries.length === 0) return <span className="text-xs text-faint">—</span>;
  return (
    <dl className="grid grid-cols-[minmax(6rem,auto)_minmax(0,1fr)] gap-x-4 gap-y-1.5">
      {entries.map(([key, item]) => (
        <div key={key} className="contents">
          <dt className="text-xs text-muted num pt-0.5" dir="ltr">
            {key}
          </dt>
          <dd className="min-w-0">
            <ReadableValue value={item} depth={depth + 1} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function SpanPayload({ value, readable }: { value: TraceAny; readable: boolean }) {
  if (!readable) {
    return (
      <pre
        className="text-xs bg-ground border border-border rounded-control p-3 overflow-auto whitespace-pre-wrap break-words num text-ink max-h-[32rem]"
        dir="ltr"
      >
        {value === undefined ? "null" : JSON.stringify(value, null, 2)}
      </pre>
    );
  }
  return (
    <div
      className="bg-ground border border-border rounded-control p-3 overflow-auto max-h-[32rem]"
      dir="ltr"
    >
      <ReadableValue value={value} />
    </div>
  );
}
