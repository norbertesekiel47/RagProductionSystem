Tier 1 Rotations refer to on-call rotations that respond to pages from automated systems.

Under GitLab's Act 2 R&D principles, feature teams own their services from first commit through healthy production, including on-call. The default is that the team that owns a service is on a Tier 1 rotation for that service's alerts, as a Service Team Engineer On Call (STEOC). Site Reliability Engineering (SRE) focuses on infrastructure, automation, reliability engineering, and the practices that help product teams become effective service owners: the SRE EOC is the first responder for shared infrastructure and platform services, the fallback for missed pages and gaps in coverage, and an escalation point for service teams.

Teams move to Tier 1 service by service through the Tier 2 path to Tier 1. Until a team has taken over the pager for a service, the SRE EOC remains the first responder for that service's alerts.

## Active Tier 1 Rotations

### SRE EOC GitLab.com

- Rotation Leader: Sarah Walker
- Coverage: 24x7
- Schedule: schedule
- Slack: #eoc-general

#### Responsibilities

The SRE EOC is paged for alerts on shared infrastructure and platform services, for services whose owning team is not yet on a Tier 1 rotation, and as the fallback when a service team misses a page or has a gap in coverage.

In addition to incident management responsibilities, the EOC also is responsible for time sensitive interrupt work required to support the production environment that is not owned by another team. This includes:

1. Reviewing and handling certain change requests (CRs). This includes:
    1. Reviewing CRs to ensure they do not conflict with any ongoing incidents or investigations
    1. Executing the CR directly if the author does not have the required permissions to make the change themselves (such as admin-level changes)
    1. Support during C1 CRs, such as database upgrades, that may occur on weekends
1. Handling incident related teleport access requests
1. Approving an exception for running ChatOps commands when they fail their safety checks
1. Investigating and fixing buggy/flapping alerts
1. Removing alerts that are no longer relevant
1. Collecting production information when requested
1. Responding to `@sre-oncall` Slack mentions
1. Assisting Release Managers with deployment problems

#### End of Year Holiday Coverage

Between mid-December and early January many team members take time off, and several Family and Friends days fall in this period. The SRE EOC rotation still needs 24x7 coverage, so we plan it ahead of time. This section covers the EOC process. For the general approach and timeline that applies to every rotation, see Holiday Coverage Planning.

##### How EOC holiday coverage is planned

1. Sign-up sheet. The EOC Coordinator opens a holiday coverage issue and shares a spreadsheet for the holiday window. EOCs add their names to their respective rotation slots they can take before the deadline given in the issue.
1. Overrides for volunteers. After the deadline, the sheet is locked and every slot with a name becomes an override on the SRE EOC schedule in incident.io.
1. Blank slots. Slots nobody signed up for are filled from the rotation:
   1. If you are on call for a blank slot on the normal rotation and have not added yourself to the sheet, you keep it. An existing shift takes precedence over the assignment steps below.
   1. If you have already added yourself to the sheet, you are not considered for blank slots.
   1. Remaining slots go to EOCs who have not added themselves to the sheet, are not on time off that day, and whose working hours cover the slot.
   1. Among those EOCs, the people who covered the fewest slots in the previous year's holiday coverage (signed up or assigned, as recorded in that year's holiday coverage issue) are assigned first. Ties are broken at random.
1. Notification. Everyone placed in a blank slot is tagged with their exact dates and times in the holiday coverage issue and in #eoc-general.

##### What you need to do

- Keep your PTO calendar up to date in Workday before the deadline. Blank slots are assigned based on who is available, so time off that isn't in Workday can't be taken into account.
- Add yourself to the sheet for the shifts you can take before the deadline. If you don't, you may be assigned a blank slot. The slots you cover this year also count in your favour when blank slots are assigned next year.
- Treat the incident.io schedule as the source of truth for who is on call. Once the sheet is locked, don't edit it. If you can't make a slot, raise a cover request in incident.io.

##### Family and Friends days

If you are on call on a Family and Friends day, you can take time off in lieu for that day. Take it within 30 calendar days of the Family and Friends day, and record it in Workday as On-Call Time in Lieu.

### GitLab Dedicated Platform

- Rotation Leader: Florbela Viegas
- Coverage: 24x7
- Schedule: schedule

### GitLab Dedicated PubSec

- Rotation Leader: Florbela Viegas
- Coverage: 24x7
- Schedule: schedule

### Incident Managers (aka IMOC)

- Rotation Leader: Devin Sylva
- Coverage: 24x7
- Schedule: schedule

## Tier-1 for Service teams (STEOC)

Service teams are paged for alerts for their owned service reducing MTTR and ensuring code ownership. This is the default on-call model for feature teams: every team that owns a service is expected to be the first responder for it, or to be on a path to becoming the first responder. Teams with a Tier 2 rotation move to Tier 1 through the Tier 2 path to Tier 1 and are added to the list below once they have taken over the pager.

The teams are paged for alerts explicitly configured to page and carry the `Service` label that the team owns. EOC is part of the escalation chain as the first fallback for missed pages.

### Responsibilities

Service teams on Tier-1 rotations are responsible for:

1. Responding to pages for alerts configured to page their owned service
2. Investigating and resolving incidents related to their owned services
3. Escalating to EOC or other Tier 2 and Tier 1 teams when the issue is outside the scope of their service or requires additional support
4. Updating alert configurations to reduce noise and improve signal quality
5. Documenting findings and resolutions in the post incident review
6. Participating in post-incident reviews & creating corrective actions to improve processes and prevent recurrence

Service teams on an active Tier-1 rotation:

#### Runners Platform

- Rotation Leader: Kam Kyrala
- Coverage: 24x5
- Schedule: Runners Platform on-call schedule

#### Further details

- Incident manager rotation is staffed by certain team members in the Engineering Group.
- More information regarding the Incident Manager role, including shift schedules, responsibilities can be found in the Incident Manager on-boarding page.
