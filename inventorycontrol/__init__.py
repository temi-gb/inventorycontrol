import pymysql

# Django's MySQL backend expects mysqlclient; use pure-Python PyMySQL in its place.
pymysql.version_info = (2, 2, 1, "final", 0)  # satisfy Django's mysqlclient version check
pymysql.install_as_MySQLdb()
