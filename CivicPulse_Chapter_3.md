# Chapter 3: System Implementation and Testing

## 3.1 Introduction

This chapter presents the design, implementation, and testing of CivicPulse, a web-based geospatial reporting portal for recording local infrastructure problems. Residents submit reports with locations and optional photographs. The system groups nearby reports into map clusters and assigns urgency scores. Planners use these records to create and update work orders, while Administrators have a separate, read-only view of system status and user records.

Implementation and testing activities were conducted against the isolated `civicpulse_test` database. Figure placeholders in this chapter indicate where screenshots from the test environment are to be inserted.

## 3.2 System Implementation

### 3.2.1 System architecture

CivicPulse uses a browser-based frontend in `frontend/index.html` and a Python FastAPI backend in `backend/main.py`. The frontend uses Leaflet to display the map and communicates with the backend over HTTP. The backend reads and writes PostgreSQL data through Psycopg and uses PostGIS geography operations to compare report locations. Uploaded images are stored as files in the local uploads directory; report records retain the corresponding photo URL.

The main data concepts are:

| Record | Purpose |
|---|---|
| User | Stores a user’s name, email, password hash, role, and creation time. |
| Cluster | Represents a map location and category with report frequency, urgency score, and status. |
| Report | Stores the submitted description, coordinates, category, optional photo URL, and associated cluster. |
| Work order | Records a crew assignment and status for a cluster. |

**Figure 3.1.** High-level CivicPulse architecture, showing the browser and Leaflet interface, FastAPI endpoints, PostgreSQL/PostGIS data store, and local photograph storage.

*[Figure 3.1 placeholder: system architecture diagram.]*

### 3.2.2 Authentication and role access

The login form allows a user to select Citizen, Planner, or Admin. The backend verifies the email and password against the stored user record and checks that the requested role matches the role stored in the database. Passwords are hashed using PBKDF2-HMAC-SHA256 with a random salt; the plaintext password is not returned by the user-list endpoint.

The initial Admin account is provisioned locally at backend startup using the `ADMIN_EMAIL` and `ADMIN_PASSWORD` environment variables. The password must contain at least 12 characters. The provisioning routine prevents an email already assigned to a non-Admin account from being used. After provisioning, the backend removes `ADMIN_PASSWORD` from its process environment. Admin access does not confer Planner permissions.

**Figure 3.2.** Authentication implementation, including password hashing and verification in `backend/main.py`, and role selection and login submission in `frontend/index.html`.

*[Figure 3.2 placeholder: authentication source-code excerpts.]*

### 3.2.3 Citizen reports, photographs, and location processing

The report form accepts a category, description, latitude, longitude, and optional photograph. The browser checks that the coordinates are valid numbers within the latitude and longitude ranges. The backend model applies the same coordinate bounds and limits the description length. Supported image formats are JPEG, PNG, and WebP.

When a photograph is selected, the browser uploads it first and receives a photo URL. The report request then sends that URL together with the report details. The backend searches for the nearest unresolved cluster of the same category within 100 metres. If one is found, the report is attached to that cluster and its frequency and urgency score are updated. Otherwise, a new cluster is created. The report itself is then stored with its coordinates and optional photo URL.

**Figure 3.3.** Citizen report form and browser-side report submission workflow.

*[Figure 3.3 placeholder: report form and submission source-code excerpts.]*

**Figure 3.4.** Backend report validation and PostGIS-based matching of reports to nearby unresolved clusters.

*[Figure 3.4 placeholder: report model and spatial-processing source-code excerpts.]*

### 3.2.4 Map clusters, urgency, and dashboard

The map displays report clusters with their category, coordinates, report count, urgency score, and status. Users can filter clusters by category or status, open the individual reports belonging to a cluster, and export the filtered cluster list as CSV.

Urgency is calculated from a category weight multiplied by the number of reports, with a time-based component that increases as a report ages and is capped. The dashboard summary supplies counts for total, active, and resolved clusters, total reports, and active work orders.

**Figure 3.5.** Cluster prioritization and map display, including urgency calculation, filtering, and map-cluster rendering.

*[Figure 3.5 placeholder: prioritization source-code excerpts and test map.]*

### 3.2.5 Administrator monitoring

The Admin Monitoring panel displays a system-status message and a read-only user directory. The directory shows name, email, role, and creation time. The backend selects only those fields and restricts `/api/users` to a valid Admin session. The panel does not support editing, deleting, or promoting accounts; those functions are outside the agreed Admin scope.

**Figure 3.6.** Administrator authorization and the read-only monitoring panel, including the user directory returned by the backend.

*[Figure 3.6 placeholder: Admin source-code excerpts and test-environment monitoring panel.]*

### 3.2.6 Planner work-order workflow

Planners can create a work order for a cluster, assign a crew, add dispatch notes, and update the order status. Creating or updating a work order requires a valid session whose role is Planner. Admin and Citizen sessions are denied those operations. Work-order status changes also update the related cluster status.

**Figure 3.7.** Planner authorization and work-order creation and status-update workflow.

*[Figure 3.7 placeholder: Planner source-code excerpts and test-environment work-order view.]*

## 3.3 System Use and Internal Walkthrough

The operational walkthrough is conducted using the isolated `civicpulse_test` database. The backend is started with the initial Admin configured locally through environment variables, and the frontend is opened in a browser. Each test account signs in using its assigned role.

In the Citizen workflow, a location is selected on the map or entered in the coordinate fields. A category and description are provided, and a supported image may be attached. After submission, the tracking ID is recorded with the test notes. The resulting cluster list, filters, individual reports, urgency scores, and CSV export are then reviewed.

The Planner workflow is performed in a separate session. It verifies work-order creation, crew assignment, dispatch notes, and status updates. The Admin workflow is also performed in a separate session and verifies access to system status and read-only user records, while confirming that work-order controls remain unavailable. Test records include the database, account role, action, expected result, and actual result; all walkthrough activity uses test data.

## 3.4 System Testing

Testing combined Python and JavaScript syntax checks, focused backend checks against `civicpulse_test`, and browser checks of role-dependent interface behavior. A dedicated pytest suite was not available; therefore, validation used focused integration checks and browser-based scenarios. Admin interface checks used controlled API responses to verify rendering and role gating, while backend authorization and user-directory behavior were separately exercised against the isolated test database.

## 3.5 Test Cases

| Test | Test data/action | Expected result |
|---|---|---|
| Valid login | Correct test email, password, and stored role | Login succeeds and a bearer session is returned. |
| Invalid login | Incorrect password | Login is rejected. |
| Report coordinate validation | Latitude or longitude outside its legal range | Request is rejected; no report is created. |
| Photo and report submission | Supported test image and valid report details | Photo upload succeeds and the report is stored with its photo URL. |
| Cluster grouping | Report close to an unresolved cluster of the same category | Report joins the existing cluster and its count/urgency are recalculated. |
| Admin user directory | Admin requests `/api/users` | User records are returned without password hashes. |
| Non-Admin user directory access | Citizen requests `/api/users` | Request is denied with HTTP 403. |
| Admin work-order access | Admin attempts to create a work order | Request is denied with HTTP 403. |
| Planner work-order controls | Planner signs in | Planner controls are enabled; Admin panel is hidden. |
| Admin UI and session restore | Admin signs in and reloads the page | Admin panel is visible after login and remains visible after reload. |
| Logout | Authenticated user signs out | Session token is removed and protected requests require login. |

## 3.6 Test Results

| Check | Result | Evidence |
|---|---|---|
| Backend Python syntax | Pass | `python -m py_compile main.py` completed successfully. |
| Frontend JavaScript syntax | Pass | Inline script parsed successfully with Node.js. |
| Test database Admin provisioning | Pass | A temporary Admin was created and authenticated against `civicpulse_test`; the temporary record was removed after testing. |
| Admin user directory | Pass | Admin received user records; the response did not contain password hashes. |
| Role restrictions | Pass | Citizen access to `/api/users` and Admin work-order creation were denied with HTTP 403. |
| Admin/Planner UI separation | Pass | Browser checks confirmed Admin monitoring visibility and Planner-only work-order controls. |
| Admin session restoration | Pass | Browser UI check with controlled API responses; after reload, the Admin panel remained active. |
| Report/photo flow | Pass | Earlier browser testing against the isolated test database completed a photo upload and report submission. |
| Invalid report coordinates | Pass | An invalid report request was rejected by backend validation. |

**Figure 3.8.** Browser-based test evidence for the Admin monitoring panel and Planner work-order interface.

*[Figure 3.8a placeholder: Admin monitoring panel populated with test data.]*

*[Figure 3.8b placeholder: Planner work-order interface.]*

## 3.7 Limitations and Future Work

The current Admin view is intentionally read-only. User editing, account suspension, and role changes are not implemented. Sessions are held in backend process memory, so a backend restart invalidates existing sessions. The current workflow also depends on local file storage for uploaded photographs; production deployment should use managed storage and suitable upload-size controls.

Before production use, move database connection details to a protected environment or secrets manager, use a dedicated production database, and avoid using demo accounts. Further work could add persistent session management, account administration with audit logging, stronger authentication such as multi-factor authentication, and automated regression tests.

## Figure Evidence and Code References

The figure placeholders are to be replaced with screenshots from the isolated test environment before submission. Source-code excerpts should show the relevant filename and function, with sufficient surrounding context to explain the implementation. Database connection details, passwords, access tokens, and personal data are excluded from all evidence. Any interface image generated using controlled API responses is identified as a UI test and is not presented as a live database result.

### Source-code excerpt index

- Figure 3.2: [password hashing](./backend/main.py#L101), [login endpoint](./backend/main.py#L253), [login form](./frontend/index.html#L280), and [login handler](./frontend/index.html#L484).
- Figure 3.3: [report form](./frontend/index.html#L362) and [browser submit handler](./frontend/index.html#L642).
- Figure 3.4: [report validation model](./backend/main.py#L54), [photo upload endpoint](./backend/main.py#L343), and [spatial report processing](./backend/main.py#L463).
- Figure 3.5: [urgency calculation](./backend/main.py#L130), [cluster query](./backend/main.py#L362), and [map cluster rendering](./frontend/index.html#L790).
- Figure 3.6: [Admin role guard](./backend/main.py#L96), [Admin provisioning](./backend/main.py#L156), [user directory endpoint](./backend/main.py#L285), [Admin panel](./frontend/index.html#L347), and [role-gated UI](./frontend/index.html#L594).
- Figure 3.7: [Planner guard](./backend/main.py#L82), [work-order creation](./backend/main.py#L627), [status updates](./backend/main.py#L670), and [work-order form](./frontend/index.html#L423).
- Admin page-reload check: [saved-session restoration](./frontend/index.html#L943).
