# Steps done till date

1) Download dataset ( From bts, It covers every US domestic flight by a reporting airline: on time, delayed, cancelled and diverted.) - done
2) logged in using "gcloud auth application-default login" - done
3) then used gcloud config set project <PROJECT_ID> to set project id - done
4) Store in gcloud bucket raw data (Buckets are stored in cloud storage --> buckets) - done


5) Now we go to bigquery --> studio, then right click on the 3 dots create dataset set region to us-central-1

6) dataset is created but empty now we go to create table
7) all done created table sreenshot is there

8) now we explore the data for which we have to use bigquerysql as the data is ammssive and cant be read and write using standard pandas too much overhead and bigquery solves that by being fast

- Accurate reason: the raw data is 16,961,476 rows × 110 columns, about 8 GB uncompressed. Loading all of it into pandas needs more memory than a standard notebook runtime has. BigQuery stores data by column and spreads the work over many machines. It reads only the columns a query uses, so each query takes seconds and the data never leaves the cloud.
-P andas can do it, It's just slower and needs more memory. "Too large for in-memory processing on one machine" is the defensible phrase.