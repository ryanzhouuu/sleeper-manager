/** Who wants to join, who has joined, and which teams are left. */
import type { ReactNode } from "react";
import {
  formatDate,
  formatMoment,
  formatPointsFor,
  formatRecord,
} from "@/lib/format";
import type { MemberChange, Members } from "@/lib/members";
import { Notice } from "../notice";
import { PopUp } from "../trade/pop-up";
import { Problem } from "../trade/problem";
import { Toggle } from "../trade/toggle";
import { Avatar } from "./avatar";

export interface MembersViewProps {
  members: Members | null;
  message: string | null;
  /** The person whose change is being saved. */
  saving: string | null;
  onChange: (change: MemberChange) => void;
  onReload: () => void;
}

export function MembersView({
  members,
  message,
  saving,
  onChange,
  onReload,
}: MembersViewProps) {
  return (
    <main className="page trade-page">
      <h1 className="visually-hidden">members</h1>
      {members ? (
        <>
          {message ? (
            <section className="block">
              <Notice text={message} next="/members" />
            </section>
          ) : null}
          <div className="trade-columns">
            <div className="column">
              {members.waiting.length > 0 ? (
                <Waiting
                  people={members.waiting}
                  saving={saving}
                  onChange={onChange}
                />
              ) : null}
              <JoinedPeople
                people={members.joined}
                saving={saving}
                onChange={onChange}
              />
            </div>
            <div className="column">
              <section className="block">
                <h2 className="label">not joined yet</h2>
                <OpenTeams teams={members.open} />
              </section>
            </div>
          </div>
        </>
      ) : (
        <section className="block">
          {message ? (
            <Problem
              text={message}
              next="/members"
              action="try again"
              onAction={onReload}
            />
          ) : (
            <p role="status">loading members…</p>
          )}
        </section>
      )}
    </main>
  );
}

function OpenTeams({ teams }: { teams: Members["open"] }) {
  if (teams === null) return <p>Unavailable while Sleeper is not answering.</p>;
  if (teams.length === 0) return <p>Every team has joined.</p>;
  return (
    <ul className="people">
      {teams.map((team, index) => (
        <li key={index} className="person">
          <div className="about">{team}</div>
        </li>
      ))}
    </ul>
  );
}

function Waiting({
  people,
  saving,
  onChange,
}: { people: Members["waiting"] } & Pick<
  MembersViewProps,
  "saving" | "onChange"
>) {
  return (
    <section className="block">
      <h2 className="label">waiting for your approval</h2>
      <ul className="people">
        {people.map(({ id, name, email, team, claimed_at }) => (
          <Row key={id} title={name} details={[email, `wants ${team}`]}>
            <div className="actions">
              {(["approve", "decline"] as const).map((action) => (
                <button
                  key={action}
                  type="button"
                  className={action === "approve" ? "analyze" : undefined}
                  aria-label={`${action} ${name}`}
                  disabled={saving === id}
                  onClick={() => onChange({ action, id, claimed_at })}
                >
                  {action}
                </button>
              ))}
            </div>
          </Row>
        ))}
      </ul>
    </section>
  );
}

function JoinedPeople({
  people,
  saving,
  onChange,
}: { people: Members["joined"] } & Pick<
  MembersViewProps,
  "saving" | "onChange"
>) {
  return (
    <section className="block">
      <h2 className="label">joined</h2>
      <ul className="people">
        {people.map((person) => {
          const { id, commissioner, finder, sleeper } = person;
          const title = person.team || person.name;
          const disabled = saving === id;
          return (
            <Row
              key={id}
              title={title}
              details={about(person)}
              picture={<Avatar src={sleeper?.image_url ?? null} name={title} />}
            >
              {commissioner ? (
                <span className="pick-detail">commissioner</span>
              ) : (
                <>
                  <Toggle
                    label={
                      <span>
                        trade finder
                        <span className="visually-hidden"> for {title}</span>
                      </span>
                    }
                    checked={finder}
                    disabled={disabled}
                    onChange={(allowed) =>
                      onChange({ action: "finder", id, allowed })
                    }
                  />
                  <Remove
                    title={title}
                    disabled={disabled}
                    onRemove={() => onChange({ action: "remove", id })}
                  />
                </>
              )}
            </Row>
          );
        })}
      </ul>
    </section>
  );
}

type Joined = Members["joined"][number];

/** The season, who they are, and when they were here; lines with nothing known are left out. */
function about(person: Joined): string[] {
  const { name, email, joined_at, last_active_at, sleeper } = person;
  return [
    [
      sleeper?.record && formatRecord(sleeper.record),
      sleeper?.streak && `${sleeper.streak.result} ${sleeper.streak.games}`,
      sleeper?.points_for != null && formatPointsFor(sleeper.points_for),
    ],
    [name, sleeper?.username && `@${sleeper.username}`],
    [email],
    [
      joined_at && `joined ${formatDate(joined_at)}`,
      last_active_at
        ? `active ${formatMoment(last_active_at)}`
        : "not active yet",
    ],
  ]
    .map((facts) => facts.filter(Boolean).join(" · "))
    .filter(Boolean);
}

function Row({
  title,
  details,
  picture,
  children,
}: {
  title: string;
  details: string[];
  picture?: ReactNode;
  children: ReactNode;
}) {
  return (
    <li className="person">
      {picture}
      <div className="about">
        {title}
        {details.map((detail) => (
          <span key={detail} className="pick-detail">
            {detail}
          </span>
        ))}
      </div>
      {children}
    </li>
  );
}

function Remove({
  title,
  disabled,
  onRemove,
}: {
  title: string;
  disabled: boolean;
  onRemove: () => void;
}) {
  return (
    <PopUp
      title={`remove ${title}`}
      button="remove"
      className="text-button"
      disabled={disabled}
    >
      <p>
        Remove {title}? They lose access right away and can ask to join again.
      </p>
      <form method="dialog" className="actions">
        <button type="submit" className="analyze" onClick={onRemove}>
          remove
        </button>
        <button type="submit">cancel</button>
      </form>
    </PopUp>
  );
}
