# Starting from a resume that already passed

A saved template is a document whose build passed. The one the user calls their own
resume is their **base document**: their own judgement of their best material and its
story. `template_list` (`callback template list`) shows what is saved; ask once which is the base if
there is more than one.

- **Tailoring is a diff against it.** Every change needs a reason in this posting:
  "replaced bullet X with Y because the posting asks for Z." A change with no posting
  reason is not made. Report each change with its reason.
- **To start:** `template_use` (`callback template use <name> --job <job-id>`) copies it, or the
  document of a role like this one, into the job's draft. Then apply the diff rather
  than sending it as it is. Every gate judges the copy again.
- **To save:** after a build passes, offer
  `template_save` (`callback template save <job-id> --name <name>`).
