-- ============================================================
-- Loan Default Risk Analysis - data preparation in MySQL
-- Data: Kaggle "Loan Prediction Based on Customer Behavior"
-- ============================================================

-- Allow MySQL to read data from a file
SET GLOBAL local_infile = 1;

-- Create the database and start using it
CREATE DATABASE IF NOT EXISTS loan_risk;
USE loan_risk;

-- Create an empty table to hold the original data
DROP TABLE IF EXISTS train_raw;
CREATE TABLE train_raw (
    id INT, income BIGINT, age INT, experience INT,
    marital_status VARCHAR(10), house_ownership VARCHAR(20),
    car_ownership VARCHAR(100), profession VARCHAR(60),
    city VARCHAR(60), state VARCHAR(60),
    current_job_yrs INT, current_house_yrs INT,
    risk_flag TINYINT
);




-- Find the folder MySQL is allowed to load files from
SHOW VARIABLES LIKE 'secure_file_priv';

USE loan_risk;
-- Empty the table before loading, so data is not loaded twice
TRUNCATE TABLE train_raw;

-- Build the exact file path for the CSV
SELECT CONCAT(REPLACE(@@secure_file_priv, '\\', '/'), 'Training Data.csv') AS my_path;



-- Load the CSV file into the table (skip the header row)
LOAD DATA INFILE 'C:/ProgramData/MySQL/MySQL Server 8.0/Uploads/Training Data.csv'
INTO TABLE train_raw
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 ROWS;

-- Check how many rows were loaded
SELECT COUNT(*) FROM train_raw;


-- DATA QUALITY CHECKS

-- Duplicates: both numbers should match
SELECT COUNT(*), COUNT(DISTINCT id) FROM train_raw;

-- Missing values: should be 0
SELECT SUM(CASE WHEN income IS NULL THEN 1 ELSE 0 END) AS missing_income,
       SUM(CASE WHEN state IS NULL THEN 1 ELSE 0 END) AS missing_state,
       SUM(CASE WHEN risk_flag IS NULL THEN 1 ELSE 0 END) AS missing_risk_flag
FROM train_raw;

-- Smallest and largest values, to spot anything impossible
SELECT MIN(income), MAX(income), MIN(age), MAX(age),
       MIN(experience), MAX(experience) FROM train_raw;

-- Look at the labels to find messy text
SELECT house_ownership, COUNT(*) FROM train_raw GROUP BY house_ownership;
SELECT DISTINCT state FROM train_raw ORDER BY state;

-- Logic check: more years in the job than total experience
SELECT COUNT(*) FROM train_raw WHERE current_job_yrs > experience;



-- CLEANING

-- Make a copy to clean, so the original data stays untouched
DROP TABLE IF EXISTS train_clean;
CREATE TABLE train_clean AS SELECT * FROM train_raw;
-- Allow updates and deletes on the copy
SET SQL_SAFE_UPDATES = 0;


-- Remove rows with more years in the job than total experience
DELETE FROM train_clean WHERE current_job_yrs > experience;

-- Remove tags like "[5]" from state and city names
UPDATE train_clean SET state = SUBSTRING_INDEX(state, '[', 1);
UPDATE train_clean SET city  = SUBSTRING_INDEX(city,  '[', 1);

-- Replace underscores with spaces
UPDATE train_clean SET state = REPLACE(state, '_', ' ');
UPDATE train_clean SET city = REPLACE(city, '_', ' ');
UPDATE train_clean SET profession = REPLACE(profession, '_', ' ');

-- Remove extra spaces
UPDATE train_clean SET state = TRIM(state), city = TRIM(city), profession = TRIM(profession);

-- Change short codes into readable labels
UPDATE train_clean SET marital_status = 'Married' WHERE marital_status = 'married';
UPDATE train_clean SET marital_status = 'Single'  WHERE marital_status = 'single';
UPDATE train_clean SET house_ownership = 'Rented'  WHERE house_ownership = 'rented';
UPDATE train_clean SET house_ownership = 'Owned'   WHERE house_ownership = 'owned';
UPDATE train_clean SET house_ownership = 'Neither' WHERE house_ownership = 'norent_noown';
UPDATE train_clean SET car_ownership = 'Owns Car' WHERE car_ownership = 'yes';
UPDATE train_clean SET car_ownership = 'No Car'   WHERE car_ownership = 'no';

-- Check that the state names are now clean
SELECT DISTINCT state FROM train_clean ORDER BY state;

-- Overall result: applicants, defaulters and default rate
-- (risk_flag is 1 or 0, so its average is the default rate)
SELECT COUNT(*) AS applicants, SUM(risk_flag) AS defaulters,
       ROUND(AVG(risk_flag) * 100, 2) AS default_rate_pct
FROM train_clean;

-- FINAL TABLE FOR POWER BI

-- Show the cleaned data with income, experience and job tenure groups.
-- The *_order columns keep the groups in the right order in charts.
-- Export this result as loan_train_clean.csv
USE loan_risk;

SELECT
    id, income, age, experience, current_job_yrs, current_house_yrs, risk_flag,
    city, state, profession, marital_status, house_ownership, car_ownership,

    -- Income groups
    CASE
        WHEN income < 1000000 THEN 'Below 10L'
        WHEN income < 2500000 THEN '10L-25L'
        WHEN income < 5000000 THEN '25L-50L'
        WHEN income < 7500000 THEN '50L-75L'
        ELSE '75L+'
    END AS income_band,
    CASE
        WHEN income < 1000000 THEN 1
        WHEN income < 2500000 THEN 2
        WHEN income < 5000000 THEN 3
        WHEN income < 7500000 THEN 4
        ELSE 5
    END AS income_band_order,

    -- Total experience groups
    CASE
        WHEN experience <= 2  THEN '0-2 yrs'
        WHEN experience <= 5  THEN '3-5 yrs'
        WHEN experience <= 10 THEN '6-10 yrs'
        ELSE '11+ yrs'
    END AS experience_band,
    CASE
        WHEN experience <= 2  THEN 1
        WHEN experience <= 5  THEN 2
        WHEN experience <= 10 THEN 3
        ELSE 4
    END AS experience_band_order,

    -- Years in current job groups
    CASE
        WHEN current_job_yrs <= 2 THEN '0-2 yrs'
        WHEN current_job_yrs <= 5 THEN '3-5 yrs'
        ELSE '6+ yrs'
    END AS job_tenure_band,
    CASE
        WHEN current_job_yrs <= 2 THEN 1
        WHEN current_job_yrs <= 5 THEN 2
        ELSE 3
    END AS job_tenure_band_order

FROM train_clean;