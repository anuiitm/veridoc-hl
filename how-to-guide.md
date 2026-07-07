# VeriDoc Admin Portal: How-To Guide

Welcome to the **VeriDoc AI Portal**. This guide details the responsibilities and capabilities of every user role within the system, from high-level platform configuration down to day-to-day document verification.

## 1. Super Admin
**The Platform Controller**

The Super Admin has the highest level of access across the entire VeriDoc system. This role is intended for IT or system administrators who manage the platform's infrastructure and security.

- **Capabilities:**
  - Full access to the **Admin Portal**.
  - **User Management:** Create new users, reset passwords, deactivate accounts, and change user roles via the *Users & Roles* tab.
  - **API Keys:** Configure the system-wide Gemini API keys required for AI evaluations.
  - Has all the permissions of an Admin.

## 2. Admin
**The Operational Manager**

Admins manage the core business logic of the verification engine but do not manage the platform's user accounts or API keys.

- **Capabilities:**
  - Can modify the Checklist via the *Edit Checklist* tab.
  - Can upload bulk credit policies using the *Smart Import* tool.
  - Can bypass the Maker-Checker workflow for urgent fixes (e.g., forcefully pushing a checklist live).
  - Can view the complete *Change History* and *Audit Trail*.

## 3. Maker (Checklist Maker)
**The Policy Architect**

The Maker translates business requirements and credit policies into actionable AI checkpoints. 

- **Capabilities:**
  - Access to the *Edit Checklist* tab to draft new rules, define required documents, and configure Gemini evaluation prompts.
  - Cannot push changes live to production. All changes made by a Maker are saved as a **Draft** and must be submitted to an Approver.

## 4. Approver
**The Quality Gatekeeper**

The Approver ensures that the rules drafted by the Maker are accurate, safe, and aligned with company policy.

- **Capabilities:**
  - Reviews pending checklist drafts submitted by Makers.
  - Can approve or reject the draft. 
  - (Note: Approvers verify the logic, but do not deploy it to production).

## 5. Applier
**The Deployment Specialist**

The Applier is responsible for the final rollout of approved rules into the live production environment.

- **Capabilities:**
  - Takes a checklist that has been approved by the Approver and publishes it as a new **Live Version**.
  - Ensures that no breaking changes disrupt ongoing verification cases.

> [!IMPORTANT]
> **Segregation of Duties (Maker-Checker Workflow)**
> To prevent unauthorized or unchecked changes to credit policies, a single user cannot act as Maker, Approver, and Applier for the same checklist change. This strict pipeline ensures compliance and accuracy.

## 6. Verifier (Checker)
**The End-User**

The Verifier is the standard end-user of the system (e.g., a credit analyst or loan officer). They do **not** have access to the Admin Portal.

- **Capabilities:**
  - Access to the **User Portal** to create new cases and upload applicant documents.
  - Triggers the AI pipeline to evaluate the uploaded documents against the *currently live checklist*.
  - Reviews the AI's findings, overrides decisions manually if necessary, and generates the final compliance report.

---

## Quick Start for Super Admins
1. Navigate to the **Users & Roles** tab.
2. Click **Create User** to onboard your team, assigning them the appropriate roles (e.g., give your credit policy team the `Maker` and `Approver` roles, and your loan officers the `Verifier` role).
3. If necessary, click **Edit** on a user to update their role or temporarily deactivate their account.
