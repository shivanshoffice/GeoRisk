const timeFormat = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata",
});

export function reportTime(value?: string | null) {
  if (!value) return "Unavailable";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : timeFormat.format(date) + " IST";
}

export function ReportVersionDetails(props: Parameters<typeof ReportVersions>[0]) {
  return <details className="explore-report-versions">
    <summary>Data and model</summary>
    <ReportVersions {...props} />
  </details>;
}

export default function ReportVersions({ data, model, updated, generated }: {
  data: string; model?: string | null; updated?: string | null; generated?: string;
}) {
  return <div className="report-versions" aria-label="Report data and model versions">
    <span>Data {data}</span><span>Model {model ?? "Unavailable"}</span>
    <span>Data last updated {reportTime(updated)}</span>
    {generated && <span>Report generated {reportTime(generated)}</span>}
  </div>;
}
