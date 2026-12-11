# 0006. Local fragment assembly

Date 2026-12-10

Use RDKit atom-map zipping on detached molecules. Fragment compilation verifies each declared dummy and attachment order, and optional caps must restore the actual hydrogen count. The template registry contains 42 curated motifs. Whole-molecule palette checks run after every graft, including custom SMARTS restrictions. Fragment IDs, surviving atom IDs, new bonds and source traces are kept in the candidate.

For two-port linkers, use a similarity transformation between the dummy positions and a source bond. For junction scaffolds, fit the permitted port permutations to the original outgoing neighbors. Place only a fitted motif per current candidate, and use the direct outline when a requested mode cannot fit one under the hard constraints. M6 owns iterative multi-edit search, calibrated scoring and diversity ranking.

The fixture exports include a linear alkyne, a three-way benzene substitution, a fused naphthalene fragment, a peptide-inspired alanine motif and a supplied ether. The peptide case showed that short artistic coordinate distances can cause MOL readback to lose its specified configuration. The CLI retained the artwork and wrote an explicitly named conventional V3000 file after checking its identity.
