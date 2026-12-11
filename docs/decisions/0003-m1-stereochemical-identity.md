# 0003. Absolute alkene stereo in an ordered graph

Date 2026-12-10

Store the stable atom IDs of two reference substituents with a specified alkene bond. The E/Z field describes absolute CIP configuration. A trans relative relationship between the supplied reference atoms can describe E or Z depending on their relative priority at the two ends.

Apply RDKit's CIP labeler before adding artistic coordinates. If the initial relative direction gives the opposite configuration, reverse the direction and check the resulting absolute label. A missing or different label after validation is a hard failure. For tetrahedral atoms, the configuration is expressed relative to the ordered incident bonds in the graph. Subsequent graph transformations must account for a changed bond order around the center.

The four-substituent regression uses three different reference pairs. All three build the same E stereoisomer and preserve its canonical isomeric SMILES. Separate fixtures verify unspecified stereo, tetrahedral enantiomers, and identity under changes to the artistic drawing.
