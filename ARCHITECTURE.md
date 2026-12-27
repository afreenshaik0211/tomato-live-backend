# Architecture — Tomato Live Backend

## Overview
Tomato Live Backend is a REST API built with **FastAPI**, **SQLAlchemy**, **PostgreSQL**, and **Redis** to power authentication, dispatch, rider management, payments, evaluation, and AI-assisted support.

## System Diagram
```text
+-------------------+        HTTP / JSON         +------------------------+
|  Client / Swagger | -------------------------> |   FastAPI App (main)   |
|  / Frontend       | <------------------------- |   Uvicorn ASGI Server  |
+-------------------+                            +-----------+------------+
                                                             |
                    +----------------------------------------+----------------------------------------+
                    |                                        |                                        |
                    v                                        v                                        v
        +-----------------------+                +-----------------------+                +-----------------------+
        |  PostgreSQL Database  |                |         Redis         |                |   External / HTTPX    |
        |  (SQLAlchemy Models)  |                |  (Cache / State Mgmt) |                |   & AI Support Layer  |
        +-----------------------+                +-----------------------+                +-----------------------+
