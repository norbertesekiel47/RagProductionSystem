# Security Policy

Department: Engineering
Access Level: engineering

## Incident Response

### Severity Levels

- **P1 (Critical)**: Data breach, active exploitation, or complete service outage.
- **P2 (High)**: Vulnerability with proven exploit path affecting production.
- **P3 (Medium)**: Vulnerability in non-production or with mitigating controls.
- **P4 (Low)**: Informational finding or hygiene issue.

### Response Playbook

1. **Detect**: Automated alerts from SIEM and anomaly detection systems.
2. **Triage**: On-call engineer validates severity within 15 minutes.
3. **Contain**: Isolate affected systems; preserve forensic evidence.
4. **Eradicate**: Remove attacker access and patch root cause.
5. **Recover**: Restore services with enhanced monitoring.
6. **Review**: Post-incident review within 72 hours.

### Communication

- Internal Slack #incidents for real-time coordination.
- External communications are owned by Legal and PR.
- Engineering-only incident postmortems are stored in the private wiki.
