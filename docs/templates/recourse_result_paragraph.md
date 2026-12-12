<!--
TEMPLATE for the one honest paragraph interpreting a recourse benchmark (task T6, rules section 3:
"report negative results too"). Copy the paragraph below into the report, replace every TODO with a
number or sentence taken from the generated table, and delete this comment. Do not tune anything
until the numbers "look good". Do not use the words in the "never write" list.

Never write: "better than", "outperforms", "beats", "superior", "guarantee", "best", "wins".
Always: name the data (SYNTHETIC or REAL), quote the interval and n, state the weakness first.
-->
On <TODO(lead): SYNTHETIC or REAL> data, with <TODO(M3): n> rejected applicants and
<TODO(M3): K> evaluation models retrained on <TODO(M3): describe the update, for example "train plus
validation data">, we compared <TODO(M1): methods>. We measured the share of evaluation models that
still approve the modified applicant ("still valid after update"): CredPath
<TODO: value, confidence interval at the policy's level, n>, naive nearest-boundary <TODO: value, interval, n>, DiCE
<TODO: value, interval, n>. **Weaknesses first:** <TODO(lead): state every metric on which CredPath
was worse or no different, with the numbers, for example effort (median cost), sparsity, coverage
(applicants with at least one path), runtime, or constraint violations>. <TODO(lead): say whether
the intervals overlap; if they do, say the data do not separate the methods on that metric.> Where
CredPath returned `low_warranty` or no path for <TODO: count> of <TODO: n> applicants, those
applicants are counted in coverage and the validity figures describe only the paths that were
returned. The warranty is *robustness under an assumed noise model*; this benchmark does not test
that assumption. **Limits of this evidence:** <TODO(lead): sample size, one dataset, one model family,
proxy evaluation ensemble, anything surprising>. We make no claim beyond these measurements.
