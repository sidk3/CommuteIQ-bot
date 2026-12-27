\getenv app_password COMMUTE_DB_PASSWORD
CREATE ROLE commute LOGIN PASSWORD :'app_password';
CREATE DATABASE commute_dev OWNER commute;
CREATE DATABASE commute_test OWNER commute;
