## Introduction

Support Engineers in the Customer Emergencies rotation coordinate operational emergencies from GitLab customers.

The Customer Emergencies rotation is one of the rotations that make up GitLab Support On-call.

## Things to Know

Before getting started, consider reviewing the following sections or to get straight into the workflow start at Handling Self-managed Emergencies section.

### How to be added to the Customer Emergencies PagerDuty rotation

To be added to the Customer Emergency On Call Rotation, you should have first completed the Customer Emergency On-Call training module and then after agreement with your manager, you should raise a new Pager Duty Issue with the Support-Ops team requesting that you are added to the appropriate Pager Duty rotation.

#### Considerations in AMER

Customer Emergency shifts are 6-hour long overlapping shifts.

Due to an increase in concurrent emergencies, we have split the AMER shift into 3 overlapping schedules that are 6-hours in length to cover the 8 hour AMER on-call window. The schedules have been split to allow engineers to cover hours that align closest with their working hours.

- AMER 1 hours: 12:00 PM to 6:00 PM EDT (16:00 to 22:00 UTC)
- AMER 2 hours: 1:00 PM to 7:00 PM EDT (17:00 to 23:00 UTC)
- AMER 3 hours: 2:00 PM to 8:00 PM EDT (18:00 to 24:00 UTC)

This leaves the first and last hours of the AMER on-call window with a single engineer on-call. If multiple emergencies come in during these times, follow the Handling multiple simultaneous emergencies workflow.

Each group is encouraged to coordinate a DRI role for the shift. The DRI will be responsible for taking assignment of the first emergency. The non-DRIs will take concurrent emergencies as they come in.

An example DRI schedule is below. Note that AMER 2 is DRI for 30 minutes longer since they will overlap with AMER 1 or AMER 3 across all of their shift hours.

- AMER 1 DRI: 12:00pm - 14:30pm EDT
- AMER 2 DRI: 14:30pm - 17:30pm EDT
- AMER 3 DRI: 17:30pm - 20:00 EDT

### Emergencies

Emergencies are critical production issues reported by GitLab customers that requires immediate assistance from GitLab Support. These are customer-initiated requests where their GitLab instance is experiencing severe degradation or complete failure, or a critical business process has stopped due to a problem encountered in GitLab. GitLab customers can submit reports on the Emergency Support form for the following other forms of emergencies:

- Self-managed Emergencies
- License Emergencies
- SaaS (GitLab.com) Emergencies
- GitLab Dedicated Emergencies
- Advanced or Signature Success Tier Emergencies

### Incidents

An Incident is an unplanned service disruption or degradation affecting GitLab.com or GitLab Dedicated infrastructure, detected and managed by GitLab's internal teams. These are platform-wide issues that impact multiple users on GitLab.com or GitLab Dedicated instance. In some cases, Emergencies reported by customers might reveal wider platform issues and trigger incidents. The DRI for incidents would be:

- Communications Manager on Call (CMOC) - GitLab.com Incidents
- GitLab Dedicated Communications Manager on Call (GDCMOC) - GitLab Dedicated Incidents

### PagerDuty

We use PagerDuty to keep track of emergencies raised by GitLab customers. For any customer emergency, you will receive a notification in the `#support_self-managed`.

### PagerDuty Status

- Triggered - "A customer has requested the attention of the on-call engineer"
- Acknowledged - "I have seen the page and am reviewing the ticket"
- Resolved - "I've engaged with the customer by sending a reply to the emergency ticket"

Note: "Resolved" in PagerDuty does not mean the underlying issue has been resolved.

### Slack Handles

You can use the following Slack handles to reach out to the assigned CEOC engineer.

- @ceoc - If you need to reach out to the current on-call engineer.
- @ceoc-next - If you need to reach out to the next on-call engineer. This is useful for scenarios where advanced communication would be beneficial like during warm handovers.

## Key Responsibilities for Customer Emergency On-Call

When serving as the Customer Emergency On-Call (CEOC) engineer, follow these key principles to ensure clear ownership and accountability:

1. Take Assignment: Immediately assign yourself to any emergency ticket you acknowledge and begin working on. This establishes you as the Directly Responsible Individual (DRI) and ensures clear ownership throughout the emergency response process.

2. Document Everything: Keep thorough notes in both Slack threads and the ticket to maintain transparency, reproducibility, and enable asynchronous collaboration.

3. Communicate Status: Keep stakeholders informed of progress and any handoffs required at the end of your shift.

4. Follow Through: Remain the DRI until the emergency is resolved or properly handed off to the next CEOC.

These principles help maintain efficiency while ensuring every emergency has clear ownership and accountability. Being the DRI means you are the single person accountable for driving the emergency to resolution. While you may collaborate with others or need to hand off the ticket during shift changes, there should never be ambiguity about who is currently responsible for an emergency ticket.

### Expectations for Support Engineers in the Customer Emergencies Rotation

#### Before On-Call

- 🎫 Maintain your regular workload during the week prior.
- 📅 Toward the end of the week (Thursday-Friday), look through your queue:
  - Identify the tickets that will need to be handed over (i.e. High priority tickets, high touch tickets, STAR'ed or escalated customers)
    - Leave the summary you would want to receive
    - Work with your network/peers/Support Pod to find an Assignee for each of those tickets
- During the week before you are on-call, discuss tickets that need to be handed over with your manager. Assign these tickets to them to ensure they have a DRI and chat through Next Steps as needed. (It's expected that your Manager will help with finding an Assignee to work on the ticket.)
  - 🔎 Identify tickets you can reasonably keep during on-call week
    - 📉Try to enter the on-call week with about ~20% less than the AQC baseline. (Current: 22)
NOTE: 💡Solving emergency tickets will count towards your AQC
- Keep an eye on the customer event calendar to stay updated on upcoming events and activities during your on-call schedule.

#### During On-Call

- Be available as soon as your shift starts.
- Organize your physical surroundings to allow for customer calls at any time during your shift.
- Plan for an additional 15-30 minutes after your shift ends to allow for cross-region handovers.
- Start your day by checking for emergencies currently in progress from the previous shift. You will be expected to be the DRI for any emergency tickets (or find a replacement DRI) which have not yet been de-escalated/resolved. This ensures that all team members can leave as soon as possible after their shift ends.
- Emergencies are unpredictable, so remember that your main objective this week is to deliver results for customers who contact CEOC.
- You may sometimes be required to contact GitLab users on behalf of another GitLab team (such as the SIRT team). Please follow the Sending Notices workflow to action these requests.
- 🔥 If one of your assigned tickets gets hot, you can STAR the ticket, or raise attention to a Support Leader who can help.
- Help with the Global queue as you can
  - Take easy win tickets (i.e. 2FA, Low priority, free user tickets) as you are able
  - Leave internal notes with next steps on tickets if you cannot take assignment
  - Pair and participate in Support Pod sessions as you are able
- 🧠 Remember: your goal this week is to take care of customers who page CEOC

#### Week After On-Call

- Take time off as needed based on how things went that weekend or the previous week
  - If you plan to take time off, please ensure that you complete any extra steps so that your pending tickets are in good hands 🫶
- If you had to leave something for later while on-call — do it now
- Ramp up as quickly as you reasonably can to normal AQC

### Handling repeat, long-running emergencies

Use your best judgment to determine if an emergency falls under this category. Examples are emergencies from the same customer, that have been triggered repeatedly across the three main regions and span over multiple days. This process encourages collaboration to reduce repetitive work and improve coordination.

Any engineer can trigger this process.
In these cases, consider:

- Creating a dedicated, `#support-escalation-` Slack channel that will be used for collaboration.
- Using Pairify to summarize previous customer emergency Slack thread conversations, and add the summaries to the new, dedicated Slack channel.
- Adding the Support Engineers involved so far to help focus on the emergency round-the-clock on weekdays.
- If the emergency is still ongoing on Friday, give a heads-up to the weekend on-call engineers across all regions to familiarize with the summary.
- Add engineering team members if they have been involved in the emergency.
- Leave detailed ticket updates and Slack summaries at the end of your shift, and perform warm handovers to the next region's team
- Continue to update the primary customer ticket with key developments to ensure a single source of truth.

## Quick Links

### CEOC Handover Schedules

- AMER Group 1 Schedule
- AMER Group 2 Schedule
- AMER Group 3 Schedule
- APAC Group 1 Primary (1.1) Schedule
- APAC Group 1 Secondary (1.2) Schedule
- APAC Group 2 Primary (2.1) Schedule
- APAC Group 2 Secondary (2.2) Schedule
- EMEA Group 1 Schedule
- EMEA Group 2 Schedule

### Support Manager On-Call Schedules

- Support Manager AMER Schedule
- Support Manager APAC Schedule
- Support Manager EMEA Schedule

### Customer Events Calendar

- Customer Events calendar

### Engineering Directory

- Engineering Directory

## Handling Self-managed Emergencies

As the CEOC you will work with the customer along with other Support Engineers to coordinate the resolution of the emergency through the following stages:

1. Stage 1: Acknowledge
1. Stage 2: Evaluate
1. Stage 3: Engage
1. Stage 4: Resolve
1. Stage 5: Close

### Stage 1: Acknowledge

1. When an emergency is triggered, you will receive an alert from PD. This could be a text, phone call, email, Slack message, or a combination of those (depending on your PagerDuty notification preferences).
1. Acknowledge the alert in PagerDuty or Slack. This means that you received the emergency page, and are starting the response process.
1. OPTIONAL: Create a new Issue to guide you through the emergency response process for Customer Emergency tickets. You can use either of these tools:
   1. Emergency Runbook Issue Template
   1. Fieldnote's emergency template
1. Open the Zendesk ticket. Assign yourself as the ticket owner to establish yourself as the Directly Responsible Individual (DRI), which prevents confusion about emergency response, ensures consistent customer communication, and creates accountability for follow-through until resolution or proper handoff.
   1. Most PagerDuty notification formats provide a direct link to the ticket.
   1. Alternatively, use Zendesk search with the term `priority: urgent` to find the ticket.

### Stage 2: Evaluate

1. Verify that the requester has an active subscription at Premium level or
   above, and is therefore entitled to emergency support. If they are not,
   lower the priority of the ticket and inform the customer kindly that their
   subscription does not include emergency support.
1. First, triage the emergency request. The on-call Support Manager is always available to work with you on this if needed.
   1. Create a Public Comment in the ticket acknowledging receipt of the
      emergency request and communicating according to the acceptance
      determination. Please note that the responding Support Engineer needs
      to add a Public Comment to ensure that the ticket SLA is "reset".
1. If we determine the situation can be downgraded, progress to
   downgrading the emergency report.

### Stage 3: Engage

1. Reach out to the customer on the ticket within the SLA to do one of these:
   1. Acknowledge the ticket, and let the customer know you are actively working on the emergency
      - Be sure to let them know what you are doing
      - Be sure to set a clear expectation that they will hear from you within a specific, short amount of time
   1. Offer a call to the customer if appropriate to the reported situation. A SaaS emergency related to a public incident published on the status page, for example, would not warrant a call.
      - Example of self-managed emergency ticket which was resolved without a call:
1. Only Resolve the PagerDuty alert after you have contacted the customer. This means that you are actively handling the emergency now and will see it through.
1. Use the PagerDuty message in `#support_self-managed` or `#support_gitlab-com` to start a Slack thread. This ensures that everyone coming into the ensuing discussion can easily identify the corresponding emergency ticket.
1. Start taking notes in the Slack to help others follow along, and help you with your follow-ups after the call.
1. Try to communicate complete ideas rather than snippets of thought. Something like "that's not good" as a response to something happening within the call isn't as helpful as "gitaly timings are really high".
1. Take and share screenshots of useful info the customer is showing you. Make sure you're not sharing anything sensitive. Let the customer know you're taking screenshots: "Could you pause there? I want to screenshot this part to share with my team".
1. After 15 minutes, if the customer has not responded to our initial contact with them, send a follow up message covering the following points:
   - The bridge created to work on the emergency.
   - If the customer is not able to join immediately, we can make other arrangements.
   - After another 15 minutes without response the bridge will be closed and the ticket will be assigned a `HIGH` priority.
   - Feel free to open a new emergency request if the need arises.
1. In case another emergency comes in while you are still engaged with an ongoing emergency, follow handling multiple simultaneous emergencies.
1. If the emergency was raised due to a GitLab.com Incident, follow customer emergencies are triggered by a GitLab incident.
1. Monitor the number of Support Engineers actively participating in the emergency response. If multiple Support Engineers join the call to assist, assess whether all are actively contributing to the resolution. As the DRI, don't hesitate to ask colleagues to step back from active participation if their input isn't currently needed - they can monitor passively and re-engage if circumstances change. Note that Support Engineers shadowing customer emergencies should continue observing as part of their learning process.

NOTE: If you need to reach the current on-call engineer and they're not accessible on Slack (for example, it's a weekend, or the end of a shift), you can manually trigger a PagerDuty incident to get their attention, selecting Customer Support as the Impacted Service and assigning it to the relevant Support Engineer.

### Stage 4: Resolve

1. Work with the customer on the call and identify the issue by:
   - Collecting logs and searching the errors.
   - Verifying configuration files.
   - Reviewing recent major changes.
   - Looking for potentially known issues affecting their environment configuration and version.
1. Help the customer handle the emergency by identifying a path forward which might look like:
   - Rolling back to their previous state by restoring a backup.
   - Rolling forward by applying patches or skipping stuck migrations.
   - Applying workarounds for known issues.
   - Fixing misconfigurations to restoring services.

### Stage 5: Close

1. After working with the customer, based on the progress you can:
   - Close the emergency if the issue is resolved.
   - Reconvene at a later point and ask customer to raise a follow up emergency if the issue is not resolved and
     additional information or resources are needed.
   - Ask help if you don't know what to do.
2. For some emergencies, it would be beneficial to conduct a retrospective after the issue is resolved,
   to help support engineers identify any areas that can be improved and iterate on it.
3. For valid emergencies, consider using Pairify to help you capture relevant information after the emergency.
   This includes GitLab URLs, Zendesk URLs, Slack handles, and Slack conversations. This helps ensure nothing gets lost in the shuffle.
   You can schedule this by using the  (`:pairify:`).

#### Triage the emergency request

Our initial task is to determine quickly the right path forward for the
emergency request. In most instances, that will mean either offering a call
or joining a call the customer has offered. There are occasions when this
is not the case.

**Most of the time we will accept the request because we
assume positive intent, and
prioritize results for customers**

- Remember you're supporting a person, not just processing a ticket: focus on
  the individual behind the request and their needs
- Consider the customer's perspective: reflect on how you would experience
  this situation if you were in their position
- Approach each request with the presumption that it's legitimate: begin
  from a place of trust in the customer and their judgment
- Focus on qualification rather than disqualification: direct your energy
  toward understanding the situation rather than finding reasons to decline
- Prioritize understanding business impact: make the customer's business
  needs central to your evaluation and decision making

To make this determination, evaluate these questions:

1. Does the request line up so well with our
   definition of Severity 1
   that it is clearly an emergency?
   - The heart of that definition is the statement that a "GitLab server or
     cluster in production is not available, or is otherwise unusable"
1. Does the request align with any of our
   criteria for exceptions?
1. Is the problem causing a significant impact to the customer's business?
   - This question intentionally allows for flexibility
   - We cannot anticipate every possible emergency scenario, so we remain open to understanding the customer's situation and acting with genuine empathy

Finally, simply consider: "what's the right thing to do for this customer?"
If you end up making your determination based solely on this question, you'll
be ok.

Remember that when a customer submits an emergency request, they are likely
feeling some sense of panic or crisis. They are likely under stress and have
immense pressure on them. Use your calmness, your empathy, your generosity to
lead them kindly out of crisis.

Later, after the crisis, if we've determined that the ticket really didn't
present an emergency, the CSM or a Support Manager can discuss with the customer
how to use the emergency service more appropriately.

| When you decide the request... | Then apply the Zendesk macro... | and communicate to the customer... |
| ------------------------------ | ------------------------------- | ---------------------------------- |
| ...meets the definition of Severity 1, | `General::Emergency::Strict Definition` | ...your plan to work the emergency. |
| ...aligns with one of our exception criteria, | `General::Emergency::Exception` | ...your plan to work the emergency. |
| ...needs more information to allow us to determine the right path forward | `General::Emergency::Needs more info` | ...that you will proceed asynchronously for the moment. |
| ...clearly does not need an emergency response, | `General::Emergency::Not an Emergency` and `Downgrade emergency ticket` | ...that their situation does not qualify for emergency service. Follow the section Handling an emergency downgrade. |

#### Communicating that you need more info

When an emergency request ticket does not contain information sufficient to
allow you to determine the appropriate path forward, send the
customer a message through the ticket:

1. explaining that in order to correctly categorize the situation, you would
   like to understand more about the effect it is having on their ability to
   work or to meet their business objectives (that is business impact)
1. asking for the specific additional context that you require in order to
   understand what problem they are facing and what help they need

Once you have enough information to make a determination, use one of the
other macros to tag the ticket with the final qualification determination. Note
that the `Needs more info` tag will intentionally remain attached.

#### Handling an emergency downgrade

##### Apply "Downgrade emergency ticket" macro

Applying the macro will lead to the following changes:

- Form will be set to Self-Managed.
- Priority will be set to High.
- Ticket stage will be set to NRT.

Adjust the form depending on the ticket type and set the priority based on our
Definitions of support impact.
If the customer submitted the emergency request related to an existing ticket,
close the emergency ticket when you deliver the downgrade message,
and be sure the existing ticket has the priority you selected.

##### Communicate the emergency downgrade

It's important that we deliver the downgrade message as carefully and
thoughtfully as possible. Customers who submit an emergency request are often
already in a static of panic, high stress, high pressure, or a combination of
those. If you feel comfortable in delivering the message to the customer, you
are encouraged to do so. If you prefer to have a manager's assistance, please
contact the on-call Support Manager.

The important details to include in the message are:

1. How we define an emergency situation
1. To what severity level we will be resetting their ticket, and why (see
   Definitions of support impact)
1. If there is an existing ticket, indicate that you will close the emergency
   ticket and continue work in the existing one
1. What kind of response they should then expect for starting work on
   the ticket
   - If the customer's situation is not quite yet an emergency, but may quickly become one,
     indicate that a support engineer will begin working on the ticket
     immediately as a high priority
   - Otherwise, indicate that a support engineer will respond according to
     normal, non-emergency SLA
1. In which ticket the non-emergency work will proceed

##### (Optional) Contact the on-call Support Manager

If at any point you would like advice or help finding additional support, contact the on-call Support Manager. The on-call manager is there to support you. They can locate additional Support Engineers if needed. This can make it easier to handle a complex emergency by having more than one person on the call, so you can share responsibilities (for example, one person takes notes in Slack while the other communicates verbally on the call). Managers are on-call during weekends, so you can page for help at any time.

#### Handling multiple simultaneous emergencies

In APAC, follow Concurrent emergencies in APAC, because each APAC shift has a Secondary engineer assignment and workflow.

In rare cases, the on-call engineer may experience concurrent emergencies triggered by separate customers. If this happens to you, please remember that you are not alone; you need only take the first step in the following process to ensure proper engagement and resolution of each emergency:

1. You: Contact the on-call Support Manager to inform them of the new incoming emergency. The Support Manager is responsible for finding an engineer to own the new emergency page.
1. Support Manager: In Slack, ping the regional support group (for example `@support-team-americas`) and request assistance from anyone who is available to assist with the new incoming emergency case.
1. Second Support Engineer: Acknowledge and resolve the emergency page to indicate that you are assisting the customer with the case.

#### Customer emergencies are triggered by a GitLab incident

If a GitLab incident is the cause for customer emergencies, check in with the CMOC and the Support Manager On-Call about whether a Support Response is relevant. A Support Response issue will be created when the incident requires a non-standard workflow or communication from Support; use this issue as a guide when you work on the emergencies. You can also collaborate on the workflow and share any information you find that would help Support Engineers to handle related tickets.

#### Concurrent emergencies in APAC

Each APAC CEOC shift has a Primary and a Secondary engineer. Group 1 covers 00:00 to 04:00 UTC and Group 2 covers 04:00 to 08:00 UTC, every day. Shift rotations roll over on Tuesday at 00:00 UTC.

| Role | Weekdays (Tuesday to Friday, and Monday) | Weekends (Saturday and Sunday) |
| ---- | ---------------------------------------- | ------------------------------ |
| Primary | CEOC x.1 engineer | The same CEOC x.1 engineer, on-call |
| Secondary | CEOC x.2 engineer (generally rostered as secondary in the week immediately prior to their Primary week) | The Shift engineer in-seat that day, for both groups |

The Primary gets every new page. The Secondary is paged only for a concurrent emergency, via a tool escalation event by the primary CEOC. On weekends, the Shift engineer's first priority stays Severity 2 FRT for Advanced and Signature Success Tier customers, until they're paged as Secondary.

When a concurrent emergency comes in while the Primary is still working on an emergency:

1. Primary: Use Escalate on the new, unresolved incident, in PagerDuty in Slack or in the PagerDuty web interface. PagerDuty pages Level 2 of the `Customer Emergency Rotation` escalation policy, which is the `Customer Emergencies - APAC Group 1 Secondary` or `Customer Emergencies - APAC Group 2 Secondary` schedule. PagerDuty no longer has a Reassign incident option.
1. Secondary: Acknowledge the page, take assignment of the ticket, and resolve the page after you've contacted the customer.
1. Primary or Secondary: If you're both engaged in emergencies, use Escalate again. PagerDuty pages the next level, the Support Manager on-call, who is responsible for finding an engineer to own the new emergency page.

If nobody is on call in the Secondary schedule, PagerDuty still shows Level 2 as the Secondary, but it pages the Support Manager on-call. If the triggered notification shows the Support Manager on-call's name, there's no Secondary on call.

If the page is already resolved, there's no Escalate option. Reopen the page (PagerDuty pages its current level again), acknowledge it, and then use Escalate.

To page a specific person directly, declare a new incident in the PagerDuty web interface or using the Slack slash command `/pd declare`:

- Primary: select the impacted service `Customer Support`. Level 1 pages the Primary on call.
- Secondary or Support Manager on-call: don't select an impacted service. Scroll down, use Assign to, then search for and assign the person on call. Check the Secondary schedule, or use the `@support-manager-oncall` Slack handle or the Support Manager schedule, to find who that is.

Assigning a person creates a new page, so reference the original page in the description of the one you create.

On weekends, Shift engineers are in the standard PagerDuty override layer of both APAC Secondary schedules. The Secondary schedules don't take PTO into account. If a Shift engineer can't cover their weekend day, they remove their own override, then tell the Support Manager on-call in `#spt_shift` and cc the Primary for that weekend. If no Secondary cover is found, an escalation that day goes straight to the Support Manager on-call.

To see who is Primary or Secondary, check the APAC schedules. For background and the current roster, see STM#7702.

### Situations that Might or Might not Be Emergencies

At times, an emergency page may come in for a situation that is not quite yet an emergency, but may quickly become one. In this situation, we want to assist the customer in preventing the situation from becoming an emergency.

If this situation arises during the week:

- Contact the on-call Support Manager to request assistance. They will work to find another Support Engineer to handle the ticket as a `high` priority that requires an immediate response.

If this situation arises during the weekend:

- Handle the page as a `high` priority ticket that requires an immediate response. Work with the customer to try to resolve or mitigate the issue before it becomes an emergency.
- If you are actively engaged with another emergency, contact the on-call Support Manager to request assistance. They will assist the customer or work to find another Support Engineer to handle the ticket as a `high` priority that requires an immediate response.

See more examples of situations that might be emergencies and situations that are not emergencies.

### Taking an emergency customer call

Taking an emergency call isn't significantly different from a normal call outside of two unique points:

- You (likely) won't have much forewarning about the subject of the call
- The desired end state is a functioning system

Try to find a colleague to join the call with you. A second person on the call can take notes, search for solutions, raise additional help in Slack, and take on the role of co-host in the event of system or network-related issues. They can also discuss and confirm ideas with you in Slack.

During the call, try to establish a rapport with the customer; empathize with their situation, and set a collaborative tone.

As early as possible, determine your options. In some cases, the best option may be rolling back a change or upgrade. The best option may also involve some loss of production data. If either of those is the case, it's okay to ask the customer if they see any other options before executing that plan.

### Post-call

Before ending an emergency customer call, let the customer know what to do if there is any follow-up, and who will be available if any follow-up is required.

For example:

> It seems like we've solved the root problem here, but if you need any help I'll be on-call for the next two hours. Feel free to open a new emergency ticket and I'll get back on a call with you right away. If it's after two hours, my colleague Francesca will be responding. I'll make sure that they have the background of the situation before I leave for the day.

When the call has ended:

1. Write post-call notes (using macro `Support::Customer Calls::Call Completed - Summary`) relevant to the customer in a public reply on the ticket.
1. Add all relevant internal-only information as an internal note on the ticket.
1. Tag the next on-call engineer in the emergency's Slack thread.
1. Review the guidance in the general On-call - Ending your on-call shift section and follow the relevant steps.

Remember that as the DRI, you maintain ownership of the ticket until one of these conditions is met:

- The emergency is resolved and the ticket is closed
- The customer confirms they no longer need emergency assistance
- You've properly handed off DRI responsibility to another engineer during your shift change
- A new emergency ticket is created for follow-up (in which case, link the tickets and ensure the new ticket has a DRI assigned)

#### When the customer emergency is not resolved

Situations may arise where a customer emergency has not been resolved, but they need to step away for an extended time period, such as overnight to get rest. Before ending the call in this situation, explain to the customer that they need to create a new emergency for follow-up. Creating a new emergency ensures that there is a DRI when the customer is available again.

For example:

> We were not able to get to a resolution today and I understand you will be away until tomorrow morning. If you come back to this and need any help, I'll be on-call for the next two hours. Feel free to open a new emergency ticket and I'll get back on a call with you right away. If it's after two hours, my colleague Francesca will be responding. I'll make sure that they have the background of the situation before I leave for the day.

When the call has ended:

1. Write post-call notes (using macro `Support::Customer Calls::Call Completed - Summary`) relevant to the customer in a public reply on the ticket.
1. Add all relevant internal-only information as an internal note on the ticket.
1. Tag the next on-call engineer in the emergency's Slack thread.
1. Merge into non-emergency ticket to consolidate and link everything.

#### When the customer emergency is resolved

As soon as the customer emergency is resolved, mark the emergency ticket as solved. Consider whether an emergency summary is necessary to add in an internal comment. Any follow up work should be in a separate ticket – do NOT continue work within the emergency ticket.

- Option 1: A related ticket already exists:
  1. Add an internal comment linking to the (solved) emergency ticket.
  1. Add an internal comment in the emergency ticket, linking to this ticket as the follow-up ticket.
  1. Check that the priority of the follow-up ticket fits.
  1. Write post-call notes (using macro `Support::Customer Calls::Call Completed - Summary`) relevant to the customer in a public reply on the follow-up ticket.
  - Be sure to let the customer know that follow up work will continue in this ticket.

- Option 2: There is no related ticket:
  1. Create a new ticket by following the steps provided in this doc How can I open a new ticket on behalf of a customer?.
  1. Let customer know in the ticket description that follow-up work will continue in this ticket.
  1. Add an internal comment linking to the (closed) emergency ticket.
  1. Add an internal comment in the emergency ticket, linking to this ticket as the follow-up ticket.
  1. Optionally, an engineer involved in the emergency can take ownership of the ticket.

Why do follow up work in another ticket?

- We are at risk of missing customer responses that may come in to the ticket after the original assignee's shift ends.
- Emergency tickets have a shorter internal NRT SLO to encourage us to respond very quickly.
- Emergency tickets count differently in our statistics.

#### Optional: create pairing issue

Another option to consider is creating a pairing issue with the label `pairing-customer_emergency`, including the support engineer(s) who provided assistance during the emergency. If your capacity is limited, you can request any engineer who was involved in the emergency to create the pairing issue on your behalf. This way, we can ensure that the necessary collaboration efforts get tracked.

## What to do if you don't know what to do

First, remember that your primary role is emergency management. You are not expected to have all the answers personally and immediately.

Your primary job is to coordinate the emergency response. That could mean:

- directing the customer to take specific actions
- finding relevant documentation or doing other research into the problem
- identifying a known bug or regression and providing a workaround
- analyzing log data

It could equally mean:

- identifying other experts on the Support team to help do the above
- reaching out to development teams to find a subject matter expert (SME)
- suggesting that the customer reach out to additional experts on their side (for example, if the problem is slow storage, you might suggest getting someone from their storage team)

Remember to say only things that help the customer and that maintain their confidence in you as the person in charge of getting their problem resolved. When you're not sure what to do, you might also be unsure what to say. Here are some phrases that might help:

- What have you done up until now to try to resolve this?
- Please give me a few minutes to check the documentation on that.
- I'm doing some research to find the answer to that; please give me a few minutes.
- I'm working on finding someone who has specific expertise in this area.
- I don't know the answer just yet, but I'm here for you and I will use all the resources at my disposal to get this resolved.

If you encounter a SaaS emergency at the weekend that you are unable to progress, then consider checking if the CMOC engineer on call is available to offer any help or guidance.

If you are still stuck and are having difficulty finding help, contact the manager on-call.

### Triggering a Developer Escalation

On rare occasions, you and the manager on-call may decide it's necessary to
escalate to
the Tier 2 On-Call Program
to get the needed developer input from subject matter experts. Keep in mind that
even with specialized expertise, it may take time for the on-call engineer to
get up to speed on the specific aspect of GitLab that is the focus of the
emergency.

To escalate to a Subject Matter Expert (SME), use the `/inc escalate` command in Slack and select the appropriate team from the “Oncall team” dropdown list. You can refer to
the Tier 2 On-Call Program
for the appropriate team and escalation criteria. When paging the Tier 2 on-call, remember they will assume this is an incident. In the `Notification Message` field, clearly state that the page is for a Sev 1 self-managed customer emergency, and include links to both the relevant Zendesk ticket and the ongoing self-managed CEOC thread.

Example Notification Message:

> Sev-1 Self-Managed Customer Emergency regarding `$issue` https://gitlab.slack.com/archives/.../... https://gitlab.zendesk.com/agent/tickets/...

Most Tier 2 SME rotations provide 24x5 coverage (Monday-Friday). Weekend escalations may have limited availability. Always check the specific team's coverage details before escalating.

When escalating to SME, monitor whether their continued active participation remains necessary as the situation evolves. If the issue moves away from their area of expertise, proactively ask if they can disengage from active participation while remaining available for re-engagement if needed. This helps maintain focus and reduces noise for both the customer and Support.

You can also refer to the Engineering Directory to help you identify the relevant teams responsible for the feature or subject area you need help on.

## Other forms of Emergencies

Customer Support provides 24/7 coverage for customers subscribed to GitLab's Advanced and Signature Success Tiers. These premium tiers, which include access to a Customer Success Architect (CSA), require continuous support and faster response times for Severity 2 issues (labeled as High Priority tickets in Zendesk).

| Success Tier | Coverage                                   |
| ------------ | ------------------------------------------ |
| Advanced     | - 24/7 High Priority coverage              |
| Signature    | - 24/7 High Priority coverage - 2hr SLA |

### Weekend Coverage

Commencing August, shift engineers will start working on Saturday in all region and provide coverage.
`@CEOC`, managed by our existing on-call rotation schedule, will temporarily be responsible for weekend coverage for these tickets on days when the shift engineer is either not onboarded yet or on PTO. Current coverage by region:

|      | Saturday | Sunday  |
| ---- | -------- | ------- |
| APAC | :white_check_mark: Shift  | :white_check_mark: Shift |
| EMEA | :white_check_mark: Shift  | :white_check_mark: Shift |
| AMER | :white_check_mark: Shift  | CEOC    |

This means we have Shift coverage in all regions on Saturdays, and in APAC and EMEA on Sundays. In APAC, the Shift engineer is also the weekend CEOC Secondary. See Concurrent emergencies in APAC.

This is Phase 2 of a 3-Phase approach detailed further in STM#6743 24/7 Shift role and it's implementation.

### PagerDuty Alerts

From 2025-05-01 PagerDuty Alerts for High Priority tickets received from customers with either of the two success tiers will be triggered over the weekend. The shift engineer or temporarily the CEOC will need to action this ticket within the SLA stated above, dependent on the customer's entitlements, which will be clearly stated in Zendesk.

### Ticket Assignment and Handling

We as a company want to treat High Priority tickets, especially from customers with a Success Tier, with urgency and action.

1. When you start your shift take over any emergencies or High priority tickets from the leaving shift engineer or CEOC that needs attention.
1. When you get paged on a High priority ticket work with the customer on Solving the pieces that are causing the ticket to be a high priority, by working towards reducing the ticket's priority.
1. There is no need to Unassign tickets over the weekend. Ticket that needs ongoing attention should be handed over to the incoming shift engineer or CEOC by using the PD alert and tickets in safe state should stay assigned to the shift engineer or CEOC leaving shift.

#### Customers with an Assigned Support Engineer (ASE)

In cases where:

- An assigned support engineer has opted to automatically assign their customer's tickets to themselves; and
- The customer creates a Severity 2 ticket on a weekend.

This will:

1. Generate a CEOC page for the ticket; and
1. Assign the ASE to the ticket.

Shift engineer or CEOC will need to respond to such tickets, even though it may have been assigned to the ASE. You can view all Unsolved, High Priority tickets for Success Tier customers in the Report: All Success Tier Customers' Unsolved Severity 2/High Tickets on the 24-7 Success Tier Coverage Zendesk Explore dashboard.

Once the customer ticket has been de-ecalated and is no longer a Severity 2/High Priority issue, reset the ticket priority, and let the customer know we will continue working with them during standard operating hours.

The Support Manager On-Call is always available to support you. Follow these steps to engage the Support Leader on the Hook (SLOTH) for assistance.

### Rollout and Monitoring

Estimated timeline for Phase 2: 2-3 months, depending on ticket volume, customer adoption and our onboarding.

Zendesk Explore Dashboard: 24-7 Success Tier Coverage

This is being closely monitored by Manager DRIs (@erikamiklos (EMEA), @ralfaro (AMER), @kslaats (APAC)) in the Zendesk Dashboard: 24-7 Success Tier Coverage.

## License Emergencies

### During the week

For license emergencies during the week, reach out to `#support_licensing-subscription` and ask for an expert there to handle the case. Ping the current Support Leader on the Hook (SLOTH) in your request so they can ensure it gets picked up. Once pinged, the Support Manager On-call is the DRI for ensuring the emergency gets handled.

In the event the customer's instance is unusable due to an expired license and you are unable to reach the L&R team or the on-call manager, generate a trial license.

#### On a weekend

##### Self-managed Subscription Emergencies

There may be times when a customer's subscription expires over the weekend, leaving their instance unusable until a new subscription is generated.

For non-trial subscriptions, you can remind the customer that if their instance is running there is no need to add a license. Kindly let the user know that their request will be handled as a standard L&R case during normal business hours. You should close the emergency ticket and ask the customer to open a new L&R ticket in case one doesn't exist yet.

Otherwise, follow the Self-Managed Weekend Emergencies - License Request workflow.

##### SaaS Subscription Emergencies

###### Subscription expired and downgraded to Free

A customer may be blocked because of a license expiring or neglecting to apply a renewal. If this happens over the weekend:

1. Look up the namespace details using chatops or a GitLab.com Admin account by using the namespaces API (https://gitlab.com/api/v4/namespaces/)
1. Check the `Trial ends on` date.
   - If it has a date, you will not need to provide a `Subscription Name` in the next step. Proceed to step 3.
   - If it is empty or null and the namespace is on a Free plan, guide the customer to navigate to the Settings -> Billing page and click on `Start a Free Ultimate trial`.
1. In the ticket, apply the `Trial Subscription - Exclusions Sign Off` macro and send the generated message to the customer. Do not proceed further until the customer has provided a written response confirming they understand the trial subscription exclusions.
1. Access the `CustomersDot Support Admin Tools` use the `Trial changes (SaaS)` option to resolve the situation.
   - Search for the namespace ID.
   - Select the pencil icon to edit the trial.
   - Select the Plan the customer had initially purchased, or use `Ultimate` if you do not have this information.
   - Set the end date to 10 days later.
   - Add the relevant Zendesk ticket link to `Zendesk ticket link` field
   - Click `Save`.
1. When the customer confirms, close the emergency ticket.
1. Alert `#support_licensing-subscription` by linking to the ticket for follow-up.

###### Multi-year subscriptions

- Note: Refer to Handling multi-year subscriptions for Self Managed licensing.

Some legacy-type subscriptions are called "multi-year" but are actually multiple, separate subscriptions sold up front to cover a multi-year period.  When a customer has a deal like this, each anniversary of the renewal requires that the next subscription be associated, or else the customer's namespace can fall back to `Free`. If this occurs, send the customer the following steps.

1. Ask the customer to login to the Customers Portal located at https://customers.gitlab.com/customers/sign_in for subscription management.
1. Follow these steps to ensure their GitLab.com account is linked.
1. Follow these steps to update the linked namespace.

If the customer's CustomersDot account is not linked to their GitLab.com account (`uid` and `Gitlab user` in the CustomersDot account is empty) and you need to act on their behalf, you can try Force Association of the subscription as a workaround.

If neither of the above resolves the issue for the customer, contact the on-call Support Manager requesting further guidance.

### SaaS Emergencies

The workflow for these calls is the same as with self-managed emergencies: success means that the customer is unblocked. In some cases,
you may even be able to fully resolve a customer's problem.

For any customer facing a SaaS Emergency you are empowered to perform any two-way door action required to unblock them without seeking approval first.

Some examples:

- manually setting a subscription level
- adding additional storage
- adding extra compute minutes
- toggling a feature flag

During a SaaS Emergency, you have additional visibility into problems that a customer may be facing.

Review:

- Using Kibana - explore GitLab.com log files to find the errors customers are encountering.
- Using Sentry - get access to the full stacktrace of errors a customer might encounter.

We're expecting, broadly that emergencies will fall into one of five categories:

- broken functionality due to a regression being pushed to GitLab.com
  - Success may mean: reproducing, identifying or creating a bug report and escalating to have a patch created and deployed.
- broken functionality due to an inconsistency in data unique to the customer, for example: a group name used to be able to have special characters in it, and now something broke because our group name has a special character in it.
  - Success may mean reproducing the error, identifying it Sentry/Kibana, escalating to have the specific data corrected (and creating a bug report so our code is better)
- GitLab.com access or "performance" degradation to the level of being unusable, for example: no access in a geographical area, CI jobs aren't being dispatched. This is the hardest class, but will generally be operational emergencies.
  - Success here means making sure it's not actually one of the top two before declaring an incident and letting the SRE team diagnose and correct the root cause.

- License / Consumption issues are preventing access to the product
  - Success here means getting the customer into a state where they're unblocked and making sure the license team is equipped to take the handover.
- a widespread incident causes multiple, successive PagerDuty alerts
  - Success here means tagging and bulk responding to the issues pointing to the GitLab.com Status Page and production issue.

#### Broken Functionality

If a customer is reporting that behavior has recently changed, first check GitLab.com Status and `#incidents` for any on-going incidents. If there's no known incident:

1. Initiate a call with the customer. You're specifically looking to:
   - observe broken behavior.
   - determine if there's a known issue, bug report, or other customers reporting similar behavior.
   - ascertain whether or not a feature flag that may have been recently turned on (see: Enabling Feature Flags on GitLab.com)
   - find/build reproduction steps devoid of customer data to build a bug report if none exists.

##### Broken functionality due to a regression or feature flag

1. Create a `~"type::bug"` issue and have the customer review it.
1. Escalate the `~"type::bug"` issue
   - If it's a new bug, or a bug with S1/S2 severity escalate using the InfraDev Escalation Process. In most cases we will generate a roll-back patch and apply it to GitLab.com.
   - If it's a feature flag, work with the who turned it on to disable it through ChatOps. In some cases, you may need to use the InfraDev Escalation Process to raise a developer.
1. If this is affecting multiple customers, declare an incident to engage the incident response team who will update the status page.
1. Once the original functionality is restored, update the customer.

##### Broken functionality due to something specific to the customer

1. Page the Support Manager on-call to review the best way to unblock the customer. It may be that you will need someone with .com console access to fully investigate / resolve.

##### Broken functionality due to an incident

If there is a known incident, it's acceptable to link to the public status page and related incident issue. Consider using `Support::SaaS::Gitlab.com::Incident First Response`.

##### Example tickets

- Feature flag broke previously working behavior: resolution was to turn off a feature-flag.
- Regression on GitLab.com broke previously working pipeline: resolution was to revert a recently deployed MR.
- Customer locked themselves out of their group by changing SAML settings

#### Consumption Issues

##### Quota of compute minutes is blocking a production deployment

A customer may be blocked because they have run out of compute minutes.

1. Advise them to purchase additional compute minutes or set up individual runners.
1. At your discretion, as a courtesy, set an additional 1000 compute minutes on their namespace through ChatOps

##### Customer has exceeded their storage quota

A customer may be blocked because they've exceeded their storage quota.

1. Advise them to purchase additional storage
1. In cases where a customer is unable to complete a purchase because of a defect or outage, as a courtesy, someone with GitLab.com admin can override the storage limit on a group.

#### A widespread incident causes multiple, successive PagerDuty alerts

If an incident occurs on GitLab.com and hasn't been posted on the status page, SaaS customers may raise emergencies in bulk.
Success in such a situation is two-fold:

1. Route customers reporting the incident to our status page, `@gitlabstatus` on Twitter and the production incident issue.
1. Sort through the alerts to ensure that there are no emergencies raised that are unrelated to the on-going incident.

If this occurs:

1. Don't panic! Slack and PD alerts may come quickly and frequently. Consider silencing both temporarily and focus on ZD.
1. Verify that an incident has been declared and that the incident is actively being worked.
1. If there is no update on the status page yet, advocate for urgency with the CMOC.
1. Choose a unique tag that will help you identify tickets, using the incident number would be typical. For example: `incident-12345`
1. Create a bulk response that points to the incident on the status page, `@gitlabstatus` on Twitter and the production issue. If any of these aren't available yet, you can send a response without to keep customers informed. You can include them in a future update.
   - Share the response that you draft or otherwise coordinate with `#support_gitlab-com` and others fielding first responses. There are likely non-emergency tickets being raised about the incident. Using the same response increases the efficiency with which we can all respond to customer inquiries about the problem.
1. Create the tag by typing it into the tag field of at least one ticket and submitting it - if you don't, it won't show as available in the bulk edit view of Zendesk.
1. Use Zendesk search to identify customer-raised emergencies:
   - `priority:urgent order_by:created_at sort:desc` will show all emergency tickets, sorted by those opened most recently
   - `priority:urgent order_by:created_at sort:desc status:new` will show all new emergencies
   - CAREFUL: Verify that each ticket is related to the incident - if it is not, follow handling multiple simultaneous emergencies
1. Use Zendesk Bulk Update to respond to all open tickets.

At any point, you may ack/resolve PD alerts. It may be faster to do so through the PagerDuty web interface.

During an incident:

- If there is no production issue to link to yet: let customers know we are actively working to address the problem and that we will follow-up with a link to a tracking issue as soon as one is created. Set the ticket to Open. Once the issue is available, send a follow-up note letting the customer know that they should follow along with the issue and that we are marking the ticket as Solved. Include a note that they should reply if they still have trouble once the production issue has been closed / the incident has been declared resolved.
- If there is a production issue to link to: let customers know we are actively working to address the problem, that they should follow along at the issue, that we are marking the ticket as Solved and they should reply if they still have trouble once the production issue has been closed / the incident has been declared resolved.

##### Using Zendesk Bulk Update

Zendesk Bulk Update is a way to mass edit and respond to tickets. During an incident, you can use it to:

- automatically tag tickets
- send a bulk response
- set status en masse

You can bulk edit tickets by:

1. From a Zendesk search click one or more checkboxes
1. Click "Edit `n` tickets" in the upper right-hand corner
1. Edit the properties of the ticket you'd like to update. During an incident that will probably be:

- A public reply
- A ticket tag

1. Click Submit with the appropriate status change

### U.S. Government On-call

U.S. Government on-call support is provided Monday through Friday between the hours of 0500 and 1700 Pacific Time for severity one issues that arise with premium and ultimate customers who have purchased 12x5 U.S. Government support. Customers who have opted for the 24x7 ultimate for high and emergency coverage can page at any time.

The current on-call schedule can be viewed in PagerDuty(Internal Link). The schedule is currently split into three, 8 hour shifts which roughly correlate with the dayshift, evening, and overnight team member hours:

- Day-shift: 05:00 - 13:00 PT
- Evenings: 13:00 - 21:00 PT
- Overnight: 21:00 - 05:00 PT

Customers are permitted to submit emergencies using email or through the emergency form in the U.S. Government support portal.

#### On-call Shift Coverage in U.S. Government

In the event that a Support Engineer needs coverage for a scheduled On-call shift, open an issue in Support Team Meta using the `us-gov-oncall-coverage` template.

Day-shift engineers needing coverage on a non-holiday weekday may give the shift to the Support Bot.  To do so, open an issue in Support Team Meta using the `us-gov-oncall-coverage` template and mention your manager for review. After ensuring that the shift(s) in question do not fall on a weekend or holiday remove the override for your shift in PagerDuty and ensure it falls back to the bot user.

#### Emergencies outside on-call hours

If a non-24x7 eligible customer submits an emergency case outside the working hours of U.S. Government Support the following will occur:

- A slack notification will trigger in the #spt_us-government channel alerting the team to an off hours emergency and indicating follow-up is needed at the start of business hours
- The `Off hours emergency request` trigger will inform the ticket submitter that it is after hours and give them the option to either create an emergency case in Global support or wait for U.S. Government support to follow-up at the next start of business hours.

##### Responding to after hours emergencies

Team members who are working after the 12x5 hours may opt to provide support for customers who are having a production emergency at the engineer's own discretion. When addressing these it is important to ensure the following is clear with the customer:

- They are not entitled to 24x7 support based on their subscription
- Emergency support is being provided as a one off exception based on the engineer's availability and future after hours support is not guaranteed

The responding engineer should also add their manager as a follower and indicate in an internal note that after hours support is being provided. This will help ensure the appropriate follow-up occurs with the customer's account team.

#### U.S. Government Emergencies in Global

U.S. Government customers with 12x5 support packages are permitted to use the global support portal for after hours emergencies if their organization's policies permit interacting and sharing information with non-U.S. citizens. The U.S. Government support team cannot confirm or deny whether a specific case belongs to a user or organization entitled to U.S. Government support. There is no requirement or restriction on who can reply to emergencies filed in the global support portal. If a user asks for a U.S. citizen please remind them they are using the global support portal where U.S. citizenship is not guaranteed and let them know if that is a requirement they should use the U.S. Government Support portal for future communication instead.

### GitLab Dedicated Emergencies

Emergencies from GitLab Dedicated come through the Customer Emergency On Call rotation. You can follow this workflow to ensure proper escalation and handoff:

#### Assessment

1. Acknowledge the emergency and assign yourself as the DRI
1. Evaluate the nature of the issue (infrastructure, availability, performance degradation)
1. Review the GitLab Dedicated Handbook for information about working with logs and viewing observability dashboards
1. Determine if customer troubleshooting steps can resolve the issue or if Dedicated SRE expertise is required. Consider using the `@spt_focus-dedicated` Slack handle to ping members of the GitLab Support team who focus on GitLab Dedicated for additional assistance

#### Engage Dedicated Team

1. If the issue requires Dedicated SRE involvement, follow the escalation process to engage the Site Reliability Engineer (SRE) on Call
1. Provide the SRE with:
   - Clear description of the customer's issue and impact
   - Any logs, screenshots, or diagnostic information you've gathered
   - Customer's current status and expectations

#### Handoff to GDCMOC

1. Once the Dedicated SRE team is actively engaged and taking ownership of the incident:
   - Confirm with the SRE that they have all necessary information
   - Notify the GitLab Dedicated Communications Manager on Call (GDCMOC) if customer communication is needed
   - If you are already on a call with the customer, let them know you will be ending the call and that the GDCMOC will provide further updates asynchronously if needed
   - Document the handoff in the ticket with internal notes
1. Close the emergency ticket once the SRE confirms they are the active DRI
1. The GDCMOC becomes responsible for:
   - Keeping the customer informed of progress
   - Sending status updates via Switchboard or Zendesk
   - Managing customer communication while the SRE team works on resolution

### Supporting 24/7 Coverage for Customers on the Advanced or Signature Success Tier  - Phase 1

Customer Support provides 24/7 coverage for customers subscribed to GitLab's Advanced and Signature Success Tiers. These premium tiers, which include access to a Customer Success Architect (CSA), require continuous support and faster response times for Severity 2 issues (labeled as High Priority tickets in Zendesk).

| Success Tier | Coverage                                   |
| ------------ | ------------------------------------------ |
| Advanced     | - 24/7 High Priority coverage              |
| Signature    | - 24/7 High Priority coverage - 2hr SLA |

#### Weekend Coverage

Commencing May, 2025 `@ceoc`, managed by our existing on-call rotation schedule, will temporarily be responsible for weekend coverage for these tickets. This means we need to provide a first reply and ensure the customer doesn't get into a critical scenario during the weekend. A team of dedicated engineers hired for the permanent 24/7 roles will use this period for onboarding and training. This is Phase 1 of a 3-Phase approach detailed further in STM#6743 24/7 Shift role and it's implementation.

#### PagerDuty Alerts

From 2025-05-01 PagerDuty Alerts for High Priority tickets received from customers with either of the two success tiers will be triggered over the weekend. The CEOC will need to action this ticket within the SLA stated above, dependent on the customer's entitlements, which will be clearly stated in Zendesk.

#### Ticket Assignment and Handling

We as a company want to treat High Priority tickets, especially from customers with a Success Tier, with urgency and action.

1. When you start your shift take over any emergencies or High priority tickets from the leaving CEOC that needs attention.
1. When you get paged on a High priority ticket work with the customer on Solving the pieces that are causing the ticket to be a high priority, by working towards reducing the ticket's priority.
1. There is no need to Unassign tickets over the weekend. Ticket that needs ongoing attention should be handed over to the incoming CEOC by using the PD alert and tickets in safe state should stay assigned to the CEOC leaving shift.

##### Customers with an Assigned Support Engineer (ASE)

In cases where:

- An assigned support engineer has opted to automatically assign their customer's tickets to themselves; and
- The customer creates a "Sev 2" (Severity 2) ticket on a weekend.

This will:

1. Generate a CEOC page for the ticket; and
1. Assign the ASE to the ticket.

CEOC will need to respond to such tickets, even though it may have been assigned to the ASE. You can view all Unsolved, High Priority tickets for Success Tier customers in the Report: All Success Tier Customers' Unsolved Severity 2/High Tickets on the 24-7 Success Tier Coverage Zendesk Explore dashboard.

Once the customer ticket has been de-ecalated and is no longer a Severity 2/High Priority issue, reset the ticket priority, and let the customer know we will continue working with them during standard operating hours.

The Support Manager On-Call is always available to support you. Follow these steps to engage the Support Leader on the Hook (SLOTH) for assistance.

#### Rollout and Monitoring

Estimated timeline for Phase 1: 1-2 months, depending on ticket volume and customer adoption.

Zendesk Explore Dashboard: 24-7 Success Tier Coverage

This is being closely monitored by Manager DRIs (@erikamiklos (EMEA), @ralfaro (AMER), @kslaats (APAC)) in the Zendesk Dashboard: 24-7 Success Tier Coverage.

### Security emergencies

In the event that an emergency is raised about a compromised GitLab.com group, we can engage the SIRT team by following the GitLab.com workflow below. For a compromised self-managed instance, follow the self-managed workflow below. SIRT does not routinely handle security incidents on self-managed instances, because the customer owns and operates the instance.

#### GitLab.com security emergency

For GitLab.com security emergencies, you can directly raise a SIRT incident by following this workflow. As part of this process, this will create a issue with SIRT.

Once the SIRT issue has been created, review the prioritization SLAs and inform the customer on when they can expect the logs.

If the customer urgently requires the logs from SIRT, engage the Support Manager on call to determine if the issue should be escalated with SIRT.

#### Self-managed security emergency

For self-managed security emergencies, ask the customer to follow these steps to mitigate the issue and preserve forensic data, which they can share with their security team or security partner for analysis. You can also share the Suspected compromised instance section of the GitLab security incident documentation. The following is a subset of what is included in that section.

1. Shut the instance down immediately.
1. Create a new instance at the exact same version and restore their most recent backup into it.
   - Avoid exposing the new instance to the Internet
   - If they do not have a copy of their `gitlab-secrets.json`, or if the only backups available are stored in `/var/opt/gitlab/backups`, mount the volume of the compromised instance to retrieve it.
1. Rotate secrets on the new instance:
   - All secrets contained within the `gitlab.rb` (such as LDAP/email passwords)
   - All secrets in CI jobs such as API keys or remote server credentials
   - GitLab Runner registration tokens and Runner environment variables
1. If the exploit used to compromise this instance is known, then upgrade the new instance to a version that contains a fix for it or apply any known patches/workarounds.
   - In the case that public access is required by the organization, remove network access restrictions once the new instance is appropriately secured.
1. Retain the compromised instance for forensics and additional data recovery.

Inform the Support Manager on call of the potential emergency. If you are unsure whether SIRT can assist with a specific case, tag `@sirt-oncall` in Slack for a quick check during triage, as described in Engage the Security Engineer On-Call. Do not offer or join a call without engaging the Support Manager on-call to align and set expectations with the customer through the ticket.

#### Requesting access to a confidential SIRT issue

By default, only the person who submits the `/security` form has access to the resulting SIRT issue. If another Support Engineer needs access to work on the related ticket—for example, to provide follow-the-sun coverage—request access by tagging `@sirt-oncall` in Slack. Include:

- The Zendesk ticket ID
- A link to the SIRT issue
- A brief explanation of why you need access

### Special handling notes

There are a few cases that require special handling. If an emergency page falls in one of these categories please follow these special handling instructions. If you think an emergency is special and not called out below, connect with the Support Manager On-call for help as how best to approach it.

#### Single user, same day purchases

There have been a few documented cases of folks purchasing a single user GitLab license specifically to raise an emergency. If you
encounter such a case, engage the Support manager on-call before offering a call.

### Customer Emergency On-Call Training Resources

#### Customer Emergency Shadow PagerDuty Schedule

The Customer Emergency Shadow Schedule can be used by anyone who wishes to shadow customer emergencies to learn before being Customer Emergency On-Call. To add yourself to the shadow rotation, speak to your manager. To modify your rotation schedule, speak to your manager. To shadow for a short span of days, you can click Schedule an Override, then click Custom duration and then select the time zone and the start and end dates and times before clicking the Create Override button to save the changes. To remove overrides, click the x on the override to be removed in the list of Upcoming Overrides on the right side of the screen.
