import type { Report } from "@/lib/league-trades";
import { signed } from "@/lib/trade-draft";

/** Color follows the displayed tenth, so a change shown as 0.0 stays white. */
export function Delta({ value }: { value: number | null }) {
  if (value === null) return <span>n/a</span>;
  const shown = signed(value);
  const sign = shown === "0.0" ? 0 : Math.sign(value);
  return (
    <span className="delta" data-sign={sign}>
      {shown}
    </span>
  );
}

/** Without a benchmark the number is a plain total, so it carries no sign or color. */
export function ReportAmount({
  value,
  report,
}: {
  value: number | null;
  report: Report;
}) {
  return report.replacement ? (
    <Delta value={value} />
  ) : (
    <span>{value?.toFixed(1) ?? "n/a"}</span>
  );
}

/** The Worker writes some sentences with signed numbers already in them. */
export function DeltaText({ text }: { text: string }) {
  return text
    .split(/((?<=\s)[+−-]\d+\.\d)/)
    .map((part, index) =>
      index % 2 ? (
        <Delta key={index} value={Number(part.replace("−", "-"))} />
      ) : (
        part
      ),
    );
}
