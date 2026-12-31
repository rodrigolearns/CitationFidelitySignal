// Original, fictional excerpts and model responses. Brackets delimit highlights.
// Keep the independent reading separate, including where the model gets it wrong.
export const cases = [
  {
    id: 'memory',
    title: 'Sleep and memory',
    field: 'Neuroscience',
    claim: {
      text: 'A short nap after learning [improves memory retention across all age groups] (Chen et al., 2021).',
      paper: 'Rest and the consolidation of new memories',
      by: 'Rivera et al., 2024',
      section: 'Introduction',
      context: 'The authors use this finding to motivate a daytime sleep program for older adults.',
    },
    source: {
      text: 'A 20-minute nap improved word recall in [adults aged 18–25]. We observed [no significant benefit in older adults].',
      paper: 'Age differences in recall after daytime sleep',
      by: 'Chen et al., 2021',
      section: 'Results',
      context:
        'Participants aged 18–25 and 65–75 were assigned to a nap or quiet rest. Recall was tested one hour later.',
    },
    first: 'NOT_SUBSTANTIATE',
    second: 'OVERSIMPLIFY',
    reason:
      'The direction of the effect matches for younger adults. The citation drops the age restriction and extends the result to everyone.',
    reading:
      'The source reports a benefit in one age group. A nonsignificant result in older adults leaves the effect there uncertain.',
    rewrite: 'A 20-minute nap improved word recall in adults aged 18–25 in this study.',
  },
  {
    id: 'roots',
    title: 'Roots under drought',
    field: 'Plant biology',
    claim: {
      text: 'Under water stress, [seedlings allocated more biomass to roots] than well-watered controls (Iqbal et al., 2022).',
      paper: 'Growth strategies in dry soils',
      by: 'Liu et al., 2025',
      section: 'Discussion',
      context: 'Both papers consider seedlings of the same grass species grown in an indoor chamber.',
    },
    source: {
      text: 'After two weeks, roots accounted for [41% of seedling biomass under water stress], compared with [29% in controls].',
      paper: 'Biomass allocation in grass seedlings',
      by: 'Iqbal et al., 2022',
      section: 'Results',
      context:
        'Plants were assigned to two watering schedules. Root allocation is the proportion of total dry mass found below ground.',
    },
    first: 'SUPPORT',
    second: null,
    reason: 'The comparison, stage of growth and measured outcome all match the claim.',
    reading:
      'The percentages support a claim about allocation. They do not tell us whether the roots were heavier in absolute terms.',
    rewrite:
      'Water-stressed seedlings allocated a larger share of their biomass to roots than controls.',
  },
  {
    id: 'coral',
    title: 'Coral recovery',
    field: 'Marine ecology',
    claim: {
      text: 'After the heatwave, [branching corals recovered faster] than massive corals (Park et al., 2020).',
      paper: 'Reef resilience after heat stress',
      by: 'Foster et al., 2023',
      section: 'Discussion',
      context: 'Recovery in both papers means a return to the colony’s pre-heatwave pigmentation.',
    },
    source: {
      text: 'Pigmentation returned to baseline in [six weeks for massive corals] and [twelve weeks for branching corals].',
      paper: 'Heat stress and coral pigmentation',
      by: 'Park et al., 2020',
      section: 'Results',
      context:
        'Colonies were tracked weekly on a single reef. The two groups experienced the same heatwave.',
    },
    first: 'CONTRADICT',
    second: 'CONTRADICT',
    reason: 'Recovery took longer in branching corals. The citing text reverses the order.',
    reading:
      'A shorter time to baseline means faster recovery. The six-week group was the massive corals.',
    rewrite: 'Massive corals recovered pigmentation faster than branching corals on this reef.',
  },
  {
    id: 'cells',
    title: 'Cell migration',
    field: 'Cell biology',
    claim: {
      text: 'We estimated migration speed using [the tracking procedure described by Patel et al. (2019)].',
      paper: 'Collective motion in epithelial cells',
      by: 'Wang et al., 2022',
      section: 'Methods',
      context:
        'The surrounding text describes linking cell positions between frames and averaging the resulting speeds.',
    },
    source: {
      text: 'We [linked centroids across consecutive frames] and divided each displacement by the time between images to obtain [cell speed].',
      paper: 'Tracking motion in microscopy images',
      by: 'Patel et al., 2019',
      section: 'Methods',
      context:
        'The passage is a protocol. The article reports its application in a different cell line.',
    },
    first: 'NOT_SUBSTANTIATE',
    second: 'NOT_SUBSTANTIATE',
    reason:
      'The source does not report a migration speed for the epithelial cells studied in the citing paper.',
    reading:
      'The model missed the purpose of this citation. It credits a method, so the protocol is sufficient support even though the cells differ.',
    rewrite:
      'We followed Patel et al. (2019) to link cell centroids and calculate speed between frames.',
    mistake: true,
  },
  {
    id: 'birds',
    title: 'Birdsong in cities',
    field: 'Animal behavior',
    claim: {
      text: 'The shift to earlier singing in urban birds [is caused by street lighting] (Diaz et al., 2023).',
      paper: 'Changing rhythms of urban songbirds',
      by: 'Allen et al., 2025',
      section: 'Introduction',
      context: 'The introduction proposes reducing artificial lighting to delay the dawn chorus.',
    },
    source: {
      text: 'Birds began singing earlier at [sites with higher nighttime light levels]. Traffic noise and artificial light [varied together] across sites.',
      paper: 'The dawn chorus along an urban gradient',
      by: 'Diaz et al., 2023',
      section: 'Results',
      context:
        'These were observational recordings. Neither light nor noise was experimentally manipulated.',
    },
    first: 'OVERSIMPLIFY',
    second: 'NOT_SUBSTANTIATE',
    reason:
      'The source links light levels and song timing but cannot isolate a causal effect of lighting.',
    reading:
      'Traffic noise is another plausible explanation. The source also leaves open the possibility of a causal effect.',
    rewrite: 'Birds began singing earlier at sites with higher nighttime light levels.',
  },
]
