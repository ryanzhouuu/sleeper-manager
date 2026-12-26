"use client";

/** Loads the summary for a range and, separately, pages of everything run. */
import { useEffect, useState } from "react";
import {
  fetchAnalytics,
  fetchRuns,
  type Range,
  type RunFilter,
  type Runs,
  type Summary,
} from "@/lib/analytics";
import { AnalyticsView } from "./analytics-view";
import type { RunListProps } from "./run-list";

export function AnalyticsApp() {
  const [range, setRange] = useState<Range>("week");
  const [attempt, setAttempt] = useState(0);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const list = useRuns();

  /** The earlier range stays, still marked as chosen, until the new one arrives. */
  useEffect(() => {
    let left = false;
    void fetchAnalytics(range).then((loaded) => {
      if (left) return;
      if (loaded.status === "ok") setSummary(loaded.data);
      setMessage(loaded.status === "ok" ? null : loaded.message);
    });
    return () => {
      left = true;
    };
  }, [range, attempt]);

  return (
    <AnalyticsView
      summary={summary}
      message={message}
      list={list}
      onRange={setRange}
      onReload={() => setAttempt((current) => current + 1)}
    />
  );
}

type Query = RunFilter & { page: number };

function useRuns(): RunListProps {
  const [query, setQuery] = useState<Query>({ member: "", tool: "", page: 0 });
  const [answered, setAnswered] = useState<Query | null>(null);
  const [loaded, setLoaded] = useState<Runs | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    let left = false;
    void fetchRuns(query).then((answer) => {
      if (left) return;
      setAnswered(query);
      setMessage(answer.status === "error" ? answer.message : null);
      if (answer.status === "ok")
        setLoaded((current) =>
          query.page > 0 && current
            ? joined(current, answer.data)
            : answer.data,
        );
      else if (query.page === 0) setLoaded(null);
    });
    return () => {
      left = true;
    };
  }, [query]);

  return {
    loaded,
    filter: query,
    message,
    onFilter: ({ member, tool }) => setQuery({ member, tool, page: 0 }),
    /** A second tap while a page loads would skip it. */
    onMore: () => {
      if (answered === query) setQuery({ ...query, page: query.page + 1 });
    },
    onReload: () => setQuery({ ...query }),
  };
}

/** New runs push older ones onto the next page, so some arrive twice. */
function joined(current: Runs, next: Runs): Runs {
  const key = (run: Runs["runs"][number]) => `${run.id} ${run.name}`;
  const known = new Set(current.runs.map(key));
  const added = next.runs.filter((run) => !known.has(key(run)));
  return { ...next, runs: [...current.runs, ...added] };
}
