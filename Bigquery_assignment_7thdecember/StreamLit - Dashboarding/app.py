import pandas as pd
import plotly.express as px
import streamlit as st
from google.cloud import bigquery


# ==================================================
# 1. PAGE CONFIGURATION
# ==================================================

st.set_page_config(
    page_title="Fitness Analytics Dashboard",
    page_icon="💪",
    layout="wide",
)

st.title("💪 Fitness Analytics Dashboard")
st.caption("Fitness profile analysis powered by Google BigQuery")


# ==================================================
# 2. LOAD DATA FROM BIGQUERY
# ==================================================


@st.cache_data(ttl=300)
def load_data():

    client = bigquery.Client(project="group-2-flight-airline-ops")

    table_id = "group-2-flight-airline-ops.fitness_dummy.users"

    query = f"""
        SELECT
            name,
            age,
            date_of_birth,
            fitness_level,
            goals,
            preferences,
            limitations
        FROM `{table_id}`
    """

    return client.query(query).to_dataframe()


try:
    df = load_data()

except Exception as error:
    st.error(f"Could not connect to BigQuery: {error}")
    st.stop()


if df.empty:
    st.warning("No fitness profiles found in the BigQuery table.")
    st.stop()


# ==================================================
# 3. DATA PREPARATION
# ==================================================

df["age"] = pd.to_numeric(df["age"], errors="coerce")

df["date_of_birth"] = pd.to_datetime(df["date_of_birth"], errors="coerce")

text_columns = [
    "name",
    "fitness_level",
    "goals",
    "preferences",
    "limitations",
]

for column in text_columns:
    df[column] = (
        df[column].fillna("Unknown").astype(str).str.strip().replace("", "Unknown")
    )

df = df.dropna(subset=["age"])
df = df[df["age"] >= 0]

if df.empty:
    st.warning("No valid fitness profiles available.")
    st.stop()


# ==================================================
# 4. SIDEBAR FILTERS
# ==================================================

st.sidebar.title("Dashboard Filters")

fitness_levels = sorted(df["fitness_level"].unique())

selected_levels = st.sidebar.multiselect(
    "Fitness Level",
    options=fitness_levels,
    default=fitness_levels,
)

goals = sorted(df["goals"].unique())

selected_goals = st.sidebar.multiselect(
    "Fitness Goals",
    options=goals,
    default=goals,
)

preferences = sorted(df["preferences"].unique())

selected_preferences = st.sidebar.multiselect(
    "Workout Preferences",
    options=preferences,
    default=preferences,
)

min_age = int(df["age"].min())
max_age = int(df["age"].max())

if min_age < max_age:
    age_range = st.sidebar.slider(
        "Age Range",
        min_value=min_age,
        max_value=max_age,
        value=(min_age, max_age),
    )

else:
    age_range = (min_age, max_age)
    st.sidebar.caption(f"All profiles have age {min_age}.")


# Apply filters

filtered_df = df[
    (df["fitness_level"].isin(selected_levels))
    & (df["goals"].isin(selected_goals))
    & (df["preferences"].isin(selected_preferences))
    & (df["age"].between(age_range[0], age_range[1]))
]


# ==================================================
# 5. KPI CARDS
# ==================================================

st.subheader("📊 Business Overview")

col1, col2, col3, col4 = st.columns(4)

col1.metric("Total Members", f"{len(filtered_df):,}")

col2.metric(
    "Average Age", f"{filtered_df['age'].mean():.1f}" if not filtered_df.empty else "—"
)

col3.metric("Fitness Levels", filtered_df["fitness_level"].nunique())

col4.metric("Unique Goals", filtered_df["goals"].nunique())

st.divider()


# ==================================================
# 6. VISUALIZATIONS
# ==================================================

if filtered_df.empty:
    st.info("No records match the selected filters.")

else:
    # ----------------------------------------------
    # Chart 1: Fitness Level Distribution
    # ----------------------------------------------

    left, right = st.columns(2)

    with left:
        st.subheader("Fitness Level Distribution")

        level_counts = filtered_df["fitness_level"].value_counts().reset_index()

        level_counts.columns = ["Fitness Level", "Members"]

        fig_level = px.bar(
            level_counts,
            x="Fitness Level",
            y="Members",
            color="Fitness Level",
            text="Members",
            title="Members by Fitness Level",
        )

        fig_level.update_layout(showlegend=False)

        st.plotly_chart(fig_level, width="stretch")

    # ----------------------------------------------
    # Chart 2: Age Distribution
    # ----------------------------------------------

    with right:
        st.subheader("Age Distribution")

        fig_age = px.histogram(
            filtered_df,
            x="age",
            nbins=15,
            title="Member Age Distribution",
            labels={"age": "Age"},
        )

        st.plotly_chart(fig_age, width="stretch")

    # ----------------------------------------------
    # Chart 3: Fitness Goals
    # ----------------------------------------------

    left, right = st.columns(2)

    with left:
        st.subheader("Popular Fitness Goals")

        goal_counts = filtered_df["goals"].value_counts().reset_index()

        goal_counts.columns = ["Goal", "Members"]

        fig_goals = px.bar(
            goal_counts,
            x="Members",
            y="Goal",
            orientation="h",
            text="Members",
            title="Members by Fitness Goal",
        )

        fig_goals.update_layout(yaxis={"categoryorder": "total ascending"})

        st.plotly_chart(fig_goals, width="stretch")

    # ----------------------------------------------
    # Chart 4: Workout Preferences
    # ----------------------------------------------

    with right:
        st.subheader("Workout Preferences")

        preference_counts = filtered_df["preferences"].value_counts().reset_index()

        preference_counts.columns = ["Preference", "Members"]

        fig_preferences = px.pie(
            preference_counts,
            names="Preference",
            values="Members",
            hole=0.45,
            title="Workout Preference Distribution",
        )

        st.plotly_chart(fig_preferences, width="stretch")

    # ----------------------------------------------
    # Chart 5: Physical Limitations
    # ----------------------------------------------

    st.subheader("Reported Physical Limitations")

    limitations_counts = filtered_df["limitations"].value_counts().reset_index()

    limitations_counts.columns = ["Limitation", "Members"]

    limitations_counts = limitations_counts[
        limitations_counts["Limitation"] != "Unknown"
    ]

    if not limitations_counts.empty:
        fig_limitations = px.bar(
            limitations_counts,
            x="Limitation",
            y="Members",
            color="Members",
            text="Members",
            title="Members by Reported Limitation",
        )

        st.plotly_chart(fig_limitations, width="stretch")

    else:
        st.info("No reported physical limitations in the selected profiles.")


# ==================================================
# 7. SEARCHABLE FITNESS PROFILE TABLE
# ==================================================

st.divider()

st.subheader("👥 Fitness Profile Details")

search_name = st.text_input("Search by member name")

table_df = filtered_df.copy()

if search_name:
    table_df = table_df[
        table_df["name"].str.contains(
            search_name,
            case=False,
            na=False,
        )
    ]


display_columns = [
    "name",
    "age",
    "date_of_birth",
    "fitness_level",
    "goals",
    "preferences",
    "limitations",
]

st.dataframe(
    table_df[display_columns],
    width="stretch",
    hide_index=True,
)

st.caption(f"Displaying {len(table_df):,} fitness profiles.")


# ==================================================
# 8. DATA REFRESH
# ==================================================

st.sidebar.divider()

if st.sidebar.button("🔄 Refresh BigQuery Data"):
    st.cache_data.clear()
    st.rerun()

st.sidebar.caption("Data refresh interval: 5 minutes")
