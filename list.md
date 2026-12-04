# Steps done till date

1) Download dataset ( From bts, It covers every US domestic flight by a reporting airline: on time, delayed, cancelled and diverted.) - done
2) logged in using "gcloud auth application-default login" - done
3) then used gcloud config set project <PROJECT_ID> to set project id - done
4) Store in gcloud bucket raw data (Buckets are stored in cloud storage --> buckets) - done


5) Now we go to bigquery --> studio, then right click on the 3 dots create dataset set region to us-central-1

6) dataset is created but empty now we go to create table