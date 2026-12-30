## Overview

The Security Incident Response Team (SIRT) is on-call 24/7/365 to assist with any security incidents. This handbook provides guidance to help identify the scope and severity of a potential security incident, followed by instructions on how to engage the Security Engineer On-Call (SEOC) if needed.

Information about SIRT responsibilities and incident ownership is available in the SIRT On-Call Guide.

## Incident Severity

Before engaging the SEOC, please review our severity levels to ensure that the incident has been assigned the appropriate level of response.

For phishing related issues, see the phishing section below. For other non-urgent issues, see the low severity issues section.

Note: Additional information on Recovery Time Objective (RTO) and Recovery Point Objective (RPO) is available on the BCP Handbook page

The following items are out of scope for SIRT and should be escalated to the respective teams mentioned below:

- Vulnerability reports and HackerOne: please escalate to Application Security
- Abuse reports and DMCA notices: please escalate to Trust & Safety
- General Customer Inquiries: please escalate to Field Security

## Low Severity Issues

For general Q&A, GitLab Security is available in the `#security_help` channel in GitLab Slack.

For low severity, non-urgent issues, SIRT can be reached by using the `@sirt-members` handle in Slack, `@sirt-oncall` to specifically request the Security Engineer On-call (SEOC) or by requesting the incident form link, using the `/security` slash command in Slack. (Note: this command does not work inside Slack threads)

Please be advised the SLA for Slack mentions is 6 hours on business days.

## Phishing

If you suspect you've received a phishing email and have not engaged with the sender, please see: What to do if you suspect an email is a phishing attack.

If you have engaged a phisher by replying to an email, clicking on a link, have sent and received text messages, or have purchased goods requested by the phisher, please engage the SEOC.

## Engage the Security Engineer On-Call

If you have identified a security incident or you need immediate assistance from the SIRT:

- Slack: use the `/security` slash command

The Slack command triggers SIRT's Escalation Workflow. You will be sent a link to file a security incident using a Tines webform. This form asks questions about the incident that help the SIRT automatically determine the severity. You can optionally choose to send a page (Severity 1 & 2).

For more information on how the form is processed and labels are assigned, consult SIRT's Security Incident Severity Matrix.

The workflow uses your answers to create an investigation, where the SEOC will determine if it needs to be escalated into an incident. Please provide as many details as possible when answering the open questions to aid the SEOC in their investigation.

For small requests like an indication if something is a security issue, questions on ongoing incidents or SIRT FYIs, team members can use the Slack handle:

- `@sirt-oncall`

This tags the current on call engineer.

If the security incident prevents you from accessing Slack:

- Email: send an email with a brief description of the issue to `panic@gitlab.com`

If paged, the SEOC will typically respond within 15 minutes and may have questions which require synchronous communication from the incident reporter. It is important when paging the SEOC that the incident reporter be prepared and available for this synchronous communication in the initial stage of the incident response.
