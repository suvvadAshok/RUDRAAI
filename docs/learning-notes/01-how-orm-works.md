# ORM (Object Relational Mapper)

ORM acts as a bridge between Python code and the database.

Instead of writing SQL queries manually, we interact with Python objects. SQLAlchemy translates these Python operations into SQL queries and executes them on the database.

Benefits:
- Reduces manual SQL writing.
- Makes code cleaner and easier to maintain.
- Database migration becomes easier because business logic remains the same while only the database configuration changes.
- Provides features like object tracking, transactions, relationships, and automatic query generation.