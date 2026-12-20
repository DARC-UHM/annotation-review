"""
Names of Tator attributes as they appear in the "attributes" dict of a localization, media or state, and the choices
for the attributes that are dropdowns in Tator.
"""
from enum import StrEnum


class TatorLocalizationAttribute(StrEnum):
    SCIENTIFIC_NAME = 'Scientific Name'
    TENTATIVE_ID = 'Tentative ID'
    MORPHOSPECIES = 'Morphospecies'
    QUALIFIER = 'Qualifier'
    REASON = 'Reason'
    IDENTIFICATION_REMARKS = 'IdentificationRemarks'
    IDENTIFIED_BY = 'Identified By'
    NOTES = 'Notes'
    ATTRACTED = 'Attracted'
    UPON = 'Upon'
    SIZE = 'Size'
    CATEGORICAL_ABUNDANCE = 'Categorical Abundance'  # dots only
    GOOD_IMAGE = 'Good Image'
    # sub only
    DEPTH = 'Depth'
    POSITION = 'Position'
    DO_TEMPERATURE = 'DO Temperature (celsius)'
    DO_CONCENTRATION = 'DO Concentration Salin Comp (mol per L)'


class TatorMediaAttribute(StrEnum):
    START_TIME = 'Start Time'
    ARRIVAL = 'Arrival'  # dropcam only
    SEAFLOOR_IMAGE = 'Seafloor Image'  # dropcam only


class TatorSubstrateAttribute(StrEnum):
    """
    Substrate attributes. Dropcams store these on the media; subs store them on Substrate states.
    """
    PRIMARY_SUBSTRATE = 'Primary Substrate'
    SECONDARY_SUBSTRATE = 'Secondary Substrate'
    BEDFORMS = 'Bedforms'
    RELIEF = 'Relief'
    SUBSTRATE_NOTES = 'Substrate Notes'
    DEPLOYMENT_NOTES = 'Deployment Notes'


# Choices for the localization attributes that are dropdowns in Tator. '--' is Tator's "not set".

class TatorAttracted(StrEnum):
    UNSET = '--'
    ATTRACTED = 'Attracted'
    NOT_ATTRACTED = 'Not Attracted'


class TatorQualifier(StrEnum):
    UNSET = '--'
    STET = 'stet.'
    INDET = 'indet.'
    CF = 'cf.'
    AFF = 'aff.'


class TatorReason(StrEnum):
    UNSET = '--'
    TO_BE_RE_EXAMINED = 'To be re-examined'
    NON_TARGET_TAXON = 'Non-target taxon'


class TatorCategoricalAbundance(StrEnum):
    UNSET = '--'
    RANGE_1_TO_19 = '1-19'
    RANGE_20_TO_49 = '20-49'
    RANGE_50_TO_99 = '50-99'
    RANGE_100_TO_999 = '100-999'
    RANGE_1000_PLUS = '1000+'


# how many individuals a dot with each categorical abundance counts as (a dot without one counts as 1)
CATEGORICAL_ABUNDANCE_COUNTS = {
    TatorCategoricalAbundance.RANGE_1_TO_19: 10,
    TatorCategoricalAbundance.RANGE_20_TO_49: 35,
    TatorCategoricalAbundance.RANGE_50_TO_99: 75,
    TatorCategoricalAbundance.RANGE_100_TO_999: 500,
    TatorCategoricalAbundance.RANGE_1000_PLUS: 1000,
}
