# Ocean Stress Monitor

This project is an interactive web dashboard designed to explore ocean warming and anthropogenic pressures on marine environments through geographic visualization and environmental data analysis.

The dashboard combines **ocean heat gain** records, **fishing activity** by country, and **marine protected areas** to provide an overview of the interactions between climate change and human activities in the world's oceans.

## Objectives

- To visualize historical ocean heat gain and its evolution over time.
- To explore fishing activity and its distribution across countries.
- To display marine and coastal protected areas using geographic data.
- To examine the relationship between ocean warming, human activities, and marine conservation.
- To provide an interactive platform for exploring marine environmental information.

## Data Used

- **Ocean Warming:** `oceanwarmingannualnoaa-copy.xlsx`. Source: https://www.nasa.gov/wp-content/

Contains annual ocean heat gain records, including the WO (World Ocean), NH (Northern Hemisphere), and SH (Southern Hemisphere) series, along with their associated standard errors.

- **Fishing Activity:** `top_fishing_countries.csv`. Source: https://github.com/jonolave/global-fishing/tree/master

Contains country-level fishing activity information, including fishing hours for 2012 and 2016, allowing comparisons between the two periods.

- **Marine Protected Areas:** `WDPA_WDOECM_Dec2026_Public_all_csv.zip`. Source: https://www.protectedplanet.net/.

  Contains information about protected areas, including their names, designation categories, marine and terrestrial classifications, geographic area, and conservation status.

- **OpenStreetMap** as the base map to provide geographic context. Credit: OpenStreetMap (https://www.openstreetmap.org/).

## Data Processing

The original datasets are processed using Python to extract, clean, and organize the information (`dashboard_data.json`) required by the web application.

The website is built using HTML, CSS, and JavaScript.

## The Expected Result

An interactive web dashboard providing:

- Fishing hours:
<img width="1436" height="552" alt="image" src="https://github.com/user-attachments/assets/19a71fda-7db7-49d3-a798-63b60c268357" />

- Fished hours:
<img width="1436" height="552" alt="image" src="https://github.com/user-attachments/assets/98876eb6-568a-40df-9656-7051f13001ca" />

- Change in fishing hours 2012-2016:
<img width="1436" height="552" alt="image" src="https://github.com/user-attachments/assets/e820df18-a74c-44a2-86cb-c92a9225150a" />

- Marine protected areas:
<img width="1436" height="552" alt="image" src="https://github.com/user-attachments/assets/355e53ca-f5ed-4767-a9a1-411cfae8562d" />

- Marine area in WDPA (km²):
<img width="1436" height="552" alt="image" src="https://github.com/user-attachments/assets/1cb76097-1880-4b55-86ae-72c3eeba7d1d" />

- Ocean heat gain over time:
<img width="771" height="465" alt="image" src="https://github.com/user-attachments/assets/e3753083-1fcf-48c3-8fdf-96ccd91b53b9" />

- Fishing hours by country 2012-2016:
<img width="631" height="456" alt="image" src="https://github.com/user-attachments/assets/0a121e53-38b8-4716-8c33-26795a9d7f15" />


The dashboard provides a starting point for exploring the combined effects of ocean warming and anthropogenic pressures on marine environments.

Link: https://badis-6.github.io/Ocean-Stress-Dashboard/

## Conclusion

This project provides an interactive platform for exploring ocean warming, fishing activity, and marine conservation information through geographic visualization and statistical analysis.

By bringing together different environmental datasets, it establishes a foundation for investigating the spatial and temporal dimensions of marine environmental stress. It can be further developed by integrating additional indicators such as sea surface temperature anomalies, marine pollution, ocean acidification, biodiversity, and other human-induced pressures.

## Contributors

- Badis Zammouri — [badiszammouri2007@gmail.com](mailto:badiszammouri2007@gmail.com)
- Mohamed Chandoul — [mohamedchandoul71@gmail.com](mailto:mohamedchandoul71@gmail.com)
