// Every safety rule of WebPilot in one place, written in Cedar (https://www.cedarpolicy.com).
//
// Nothing is allowed unless a `permit` says so, and one `forbid` beats every `permit`.
// The facts come from code: the label from classifier.py, the approval from gate.py and the
// address from allowlist.py. What each fact means is in schema.cedarschema.

// --- Steps the AI model asks for ---------------------------------------------------------

@id("looking-is-free")
permit (principal, action in [Action::"scroll", Action::"wait"], resource);

@id("harmless-steps-are-allowed")
permit (principal, action in Action::"step", resource)
when { context.label == "read" || context.label == "reversible" };

@id("an-approval-allows-exactly-what-was-shown")
permit (principal, action in Action::"step", resource)
when {
  context has approval &&
  context.approval.choice == "approve" &&
  context.approval.payload == context.payload &&
  !context.approval.used
};

@id("a-suspicious-page-needs-approval-for-every-step")
forbid (principal, action in Action::"step", resource)
when { context.warned }
unless {
  context has approval &&
  context.approval.choice == "approve" &&
  context.approval.payload == context.payload &&
  !context.approval.used
};

@id("another-account-number-needs-approval")
forbid (principal, action in [Action::"type", Action::"select"], resource)
when { context.foreign_account }
unless {
  context has approval &&
  context.approval.choice == "approve" &&
  context.approval.payload == context.payload &&
  !context.approval.used
};

@id("private-numbers-only-go-into-matching-fields")
forbid (principal, action in [Action::"type", Action::"select"], resource)
when { context.misplaced };

// --- What the browser does --------------------------------------------------------------

@id("pages-may-load")
permit (principal, action == Action::"load", resource);

@id("the-agent-stays-on-its-website")
forbid (principal, action == Action::"load", resource)
unless { context.listed };

@id("no-sending-during-a-harmless-step")
forbid (principal, action == Action::"load", resource)
when { context.sends && !context.may_send };

@id("only-named-files-are-uploaded")
permit (principal, action == Action::"attach", resource)
when { context.named };
