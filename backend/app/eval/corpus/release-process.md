# Release Process
We release to production every Tuesday and Thursday at 10 am. Changes must be merged by 5 pm the day before to be included.

## Before a release
Every change needs one approving review and a green test run. Database migrations also need a review from the platform team.

## Rolling back
The release captain can roll back without asking anyone. Run the rollback command with the previous version number, then post in the releases channel.

## Release freeze
There are no releases between 18 December and 3 January, except for security fixes.

## Feature flags
New features ship behind a flag that is off by default. Remove the flag within 60 days of turning the feature on for everyone.
