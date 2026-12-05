\# Test evidence



\## Automated tests



\- Environment: Windows, PowerShell, project virtual environment

\- Command: `.\\venv\\Scripts\\python.exe -m pytest -q`

\- Date: \[enter the date you ran the tests]

\- Result: \[paste the final pytest summary]



\# Manual browser checks



&#x20;Check | Expected result | Actual result |

&#x20;Patient requests a visit with Dr Maya Shah | The request shows the preferred clinician and Requested status | \[record what you saw] |

&#x20;Administrator schedules the visit | The booking becomes Confirmed and shows the selected time | \[record what you saw] 

&#x20;Assigned clinician completes the visit | The consultation moves to Completed consultations | \[record what you saw] |

&#x20;Patient opens their dashboard afterwards | The visit shows Completed and the private note stays hidden | \[record what you saw] |

