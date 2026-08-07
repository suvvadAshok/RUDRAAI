# Engine

The Engine is responsible for communicating with the database.

It stores the database configuration and knows how to establish connections.

Creating an Engine does not immediately connect to the database. SQLAlchemy opens a real connection only when it is actually needed.

Only one Engine is created for the entire application, and multiple Sessions reuse this Engine.


# Things to Remember

- One Engine per application.
- Multiple Sessions per Engine.
- Engine does not immediately connect.
- Engine only knows how to connect.