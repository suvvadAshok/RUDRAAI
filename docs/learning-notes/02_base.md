# Base

A model should inherit from the Base class.

By inheriting from Base, SQLAlchemy recognizes the class as a database model and registers it in its metadata.

If a class does not inherit from Base, SQLAlchemy treats it as a normal Python class and ignores it while creating database tables.