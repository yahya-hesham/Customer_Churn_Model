/* DECIVA - Customer Churn: reference schema for SQL Server 2019 or later.

   DESIGN REFERENCE ONLY. It has not been applied to any database. The backend developer owns the final schema.
   Names follow the Product Demand reference schema. Tables marked REUSE exist there; only the columns churn needs are shown.

   A. Business tables (REUSE, with additions)   B. Model registry (REUSE)   C. Churn tables (NEW)

   Tenant isolation: every organization-owned row carries OrganizationId, and foreign keys between such rows include it. */

/* ---------- A. BUSINESS TABLES (REUSE) ---------------------------------------------------------------- */

CREATE TABLE dbo.Organizations (
    OrganizationId        INT            IDENTITY(1,1) NOT NULL,
    Name                  NVARCHAR(200)  NOT NULL,
    TimeZoneId            VARCHAR(64)    NOT NULL CONSTRAINT DF_Organizations_TimeZone DEFAULT ('UTC'),
    CurrencyCode          CHAR(3)        NULL,
    SalesHistoryStart     DATE           NULL,           -- ADD: first day of continuous sales history
    SalesCompleteThrough  DATE           NULL,           -- ADD: last day whose sales are all imported. Decides as_of_date and outcome maturity
    CONSTRAINT PK_Organizations PRIMARY KEY CLUSTERED (OrganizationId)
);
GO

CREATE TABLE dbo.Customers (
    CustomerId            INT            IDENTITY(1,1) NOT NULL,
    OrganizationId        INT            NOT NULL,
    -- Sent to the service as customer_id. Text, case-sensitive, never converted to a number.
    ExternalCustomerId    NVARCHAR(128)  COLLATE Latin1_General_100_BIN2 NOT NULL,
    Age                   TINYINT        NULL,
    ReceivesFashionNews   BIT            NULL,           -- fn
    IsActiveForNews       BIT            NULL,           -- active
    ClubMemberStatus      VARCHAR(20)    NULL,           -- ACTIVE, PRE-CREATE, LEFT CLUB
    FashionNewsFrequency  VARCHAR(20)    NULL,           -- NONE, Monthly, Regularly
    IsDeleted             BIT            NOT NULL CONSTRAINT DF_Customers_IsDeleted DEFAULT (0),
    CONSTRAINT PK_Customers PRIMARY KEY CLUSTERED (CustomerId),
    CONSTRAINT UQ_Customers_External UNIQUE (OrganizationId, ExternalCustomerId),
    CONSTRAINT UQ_Customers_Id_Organization UNIQUE (CustomerId, OrganizationId),      -- target of tenant-safe foreign keys
    CONSTRAINT FK_Customers_Organizations FOREIGN KEY (OrganizationId) REFERENCES dbo.Organizations (OrganizationId)
);
GO

CREATE TABLE dbo.Products (
    ProductId              INT            IDENTITY(1,1) NOT NULL,
    OrganizationId         INT            NOT NULL,
    ArticleId              INT            NOT NULL,      -- as in Product Demand. Any type works here if both churn exports print it the same way
    ProductGroupName       NVARCHAR(100)  NOT NULL CONSTRAINT DF_Products_Group DEFAULT (N'Unknown'),
    ProductTypeNo          INT            NULL,          -- ADD: H&M taxonomy codes used by the model
    GraphicalAppearanceNo  INT            NULL,          -- ADD
    ColourGroupCode        INT            NULL,          -- ADD
    DepartmentNo           INT            NULL,          -- ADD
    IndexGroupNo           INT            NULL,          -- ADD
    GarmentGroupNo         INT            NULL,          -- ADD
    CONSTRAINT PK_Products PRIMARY KEY CLUSTERED (ProductId),
    CONSTRAINT UQ_Products_Organization_Article UNIQUE (OrganizationId, ArticleId),
    CONSTRAINT UQ_Products_Id_Organization UNIQUE (ProductId, OrganizationId),
    CONSTRAINT FK_Products_Organizations FOREIGN KEY (OrganizationId) REFERENCES dbo.Organizations (OrganizationId)
);
GO

CREATE TABLE dbo.SalesTransactions (
    SalesTransactionId  BIGINT        IDENTITY(1,1) NOT NULL,
    OrganizationId      INT           NOT NULL,
    CustomerId          INT           NULL,              -- ADD: NULL for anonymous sales
    TransactionNumber   NVARCHAR(64)  NOT NULL,
    SaleDate            DATE          NOT NULL,          -- calendar date in the organization's time zone
    SalesChannelId      TINYINT       NOT NULL,          -- ADD: 1 store, 2 online
    Status              VARCHAR(20)   NOT NULL CONSTRAINT DF_SalesTransactions_Status DEFAULT ('Completed'),
    CONSTRAINT PK_SalesTransactions PRIMARY KEY CLUSTERED (SalesTransactionId),
    CONSTRAINT UQ_SalesTransactions_Number UNIQUE (OrganizationId, TransactionNumber),
    CONSTRAINT UQ_SalesTransactions_Id_Organization UNIQUE (SalesTransactionId, OrganizationId),
    CONSTRAINT CK_SalesTransactions_Status CHECK (Status IN ('Pending', 'Completed', 'Cancelled')),
    CONSTRAINT FK_SalesTransactions_Customers FOREIGN KEY (CustomerId, OrganizationId) REFERENCES dbo.Customers (CustomerId, OrganizationId)
);
-- ADD: outcome check and value-at-risk look up one customer's sales by date
CREATE INDEX IX_SalesTransactions_Customer ON dbo.SalesTransactions (OrganizationId, CustomerId, SaleDate) INCLUDE (Status, SalesChannelId);
GO

CREATE TABLE dbo.SalesTransactionItems (
    SalesTransactionItemId BIGINT          IDENTITY(1,1) NOT NULL,   -- sent as transaction_line_id
    SalesTransactionId     BIGINT          NOT NULL,
    OrganizationId         INT             NOT NULL,
    LineNumber             INT             NOT NULL,
    ProductId              INT             NOT NULL,
    Quantity               INT             NOT NULL,
    UnitPrice              DECIMAL(19,10)  NOT NULL,
    IsReturn               BIT             NOT NULL CONSTRAINT DF_SalesTransactionItems_IsReturn DEFAULT (0),
    CONSTRAINT PK_SalesTransactionItems PRIMARY KEY CLUSTERED (SalesTransactionItemId),
    CONSTRAINT UQ_SalesTransactionItems_Line UNIQUE (SalesTransactionId, LineNumber),
    CONSTRAINT CK_SalesTransactionItems_Quantity CHECK (Quantity > 0),
    CONSTRAINT FK_SalesTransactionItems_Transactions FOREIGN KEY (SalesTransactionId, OrganizationId)
        REFERENCES dbo.SalesTransactions (SalesTransactionId, OrganizationId),
    CONSTRAINT FK_SalesTransactionItems_Products FOREIGN KEY (ProductId, OrganizationId) REFERENCES dbo.Products (ProductId, OrganizationId)
);
GO

/* ---------- B. MODEL REGISTRY (REUSE) ------------------------------------------------------------------ */

CREATE TABLE dbo.AIModels (
    AIModelId    INT            IDENTITY(1,1) NOT NULL,
    ModelKey     VARCHAR(50)    NOT NULL,                -- 'customer_churn'
    DisplayName  NVARCHAR(200)  NOT NULL,
    CONSTRAINT PK_AIModels PRIMARY KEY CLUSTERED (AIModelId),
    CONSTRAINT UQ_AIModels_ModelKey UNIQUE (ModelKey)
);
GO

CREATE TABLE dbo.AIModelVersions (
    AIModelVersionId   INT            IDENTITY(1,1) NOT NULL,
    AIModelId          INT            NOT NULL,
    Version            VARCHAR(64)    NOT NULL,          -- model.model_version, 'churn_v3_xgb_full'
    Algorithm          NVARCHAR(100)  NOT NULL,          -- 'XGBoost + Platt scaling'
    ArtifactSha256     CHAR(64)       NULL,              -- ADD: model.artifact_sha256
    CONSTRAINT PK_AIModelVersions PRIMARY KEY CLUSTERED (AIModelVersionId),
    CONSTRAINT UQ_AIModelVersions_Version UNIQUE (AIModelId, Version),
    CONSTRAINT FK_AIModelVersions_AIModels FOREIGN KEY (AIModelId) REFERENCES dbo.AIModels (AIModelId)
);
GO

/* ---------- C. CHURN TABLES (NEW) ---------------------------------------------------------------------- */

CREATE TABLE dbo.ChurnRuns (
    ChurnRunId          BIGINT            IDENTITY(1,1) NOT NULL,
    OrganizationId      INT               NOT NULL,
    IdempotencyKey      VARCHAR(128)      NOT NULL,      -- saved before the upload
    ServiceRunId        UNIQUEIDENTIFIER  NULL,          -- run_id returned by POST /v1/churn/runs
    AIModelVersionId    INT               NULL,          -- known once the service has answered
    ThresholdVersion    VARCHAR(64)       NULL,
    DecisionThreshold   DECIMAL(9,8)      NULL,
    AsOfDate            DATE              NOT NULL,      -- last day whose sales were used
    HorizonDays         SMALLINT          NOT NULL CONSTRAINT DF_ChurnRuns_Horizon DEFAULT (90),
    HistoryStart        DATE              NOT NULL,
    OutcomeEndDate      AS DATEADD(DAY, HorizonDays, AsOfDate) PERSISTED NOT NULL,   -- last day of the outcome window
    Status              VARCHAR(20)       NOT NULL CONSTRAINT DF_ChurnRuns_Status DEFAULT ('Pending'),
    IsActive            BIT               NOT NULL CONSTRAINT DF_ChurnRuns_IsActive DEFAULT (0),
    CustomersKnown      INT               NULL,          -- counts.customers_known, _eligible, _scored
    CustomersEligible   INT               NULL,
    CustomersScored     INT               NULL,
    WarningsJson        NVARCHAR(MAX)     NULL,
    ErrorCode           VARCHAR(64)       NULL,
    ErrorMessage        NVARCHAR(2000)    NULL,
    RequestedAtUtc      DATETIME2(0)      NOT NULL CONSTRAINT DF_ChurnRuns_Requested DEFAULT (SYSUTCDATETIME()),
    CompletedAtUtc      DATETIME2(0)      NULL,
    CONSTRAINT PK_ChurnRuns PRIMARY KEY CLUSTERED (ChurnRunId),
    CONSTRAINT UQ_ChurnRuns_Id_Organization UNIQUE (ChurnRunId, OrganizationId),
    CONSTRAINT UQ_ChurnRuns_Key UNIQUE (OrganizationId, IdempotencyKey),
    CONSTRAINT CK_ChurnRuns_Status CHECK (Status IN ('Pending', 'Running', 'Succeeded', 'Failed')),
    CONSTRAINT CK_ChurnRuns_Active CHECK (IsActive = 0 OR (Status = 'Succeeded' AND CustomersScored = CustomersEligible)),
    CONSTRAINT CK_ChurnRuns_Warnings CHECK (WarningsJson IS NULL OR ISJSON(WarningsJson) = 1),
    CONSTRAINT FK_ChurnRuns_Organizations FOREIGN KEY (OrganizationId) REFERENCES dbo.Organizations (OrganizationId),
    CONSTRAINT FK_ChurnRuns_AIModelVersions FOREIGN KEY (AIModelVersionId) REFERENCES dbo.AIModelVersions (AIModelVersionId)
);
-- at most ONE active run per organization, scoring date and horizon. A rerun replaces it.
CREATE UNIQUE INDEX UX_ChurnRuns_Active ON dbo.ChurnRuns (OrganizationId, HorizonDays, AsOfDate) WHERE IsActive = 1;
CREATE UNIQUE INDEX UX_ChurnRuns_ServiceRunId ON dbo.ChurnRuns (ServiceRunId) WHERE ServiceRunId IS NOT NULL;
GO

CREATE TABLE dbo.ChurnPredictions (
    ChurnRunId        BIGINT        NOT NULL,
    CustomerId        INT           NOT NULL,
    OrganizationId    INT           NOT NULL,            -- repeated: a prediction can never join a run and a customer of different tenants
    ChurnProbability  DECIMAL(9,8)  NOT NULL,
    PredictedChurn    BIT           NOT NULL,            -- at the model's own threshold
    RiskTier          VARCHAR(10)   NOT NULL,            -- the model's High / Medium / Low
    CONSTRAINT PK_ChurnPredictions PRIMARY KEY CLUSTERED (ChurnRunId, CustomerId),    -- one row per run and customer
    CONSTRAINT CK_ChurnPredictions_Probability CHECK (ChurnProbability BETWEEN 0 AND 1),
    CONSTRAINT CK_ChurnPredictions_Tier CHECK (RiskTier IN ('High', 'Medium', 'Low')),
    CONSTRAINT FK_ChurnPredictions_Runs FOREIGN KEY (ChurnRunId, OrganizationId) REFERENCES dbo.ChurnRuns (ChurnRunId, OrganizationId) ON DELETE CASCADE,
    CONSTRAINT FK_ChurnPredictions_Customers FOREIGN KEY (CustomerId, OrganizationId) REFERENCES dbo.Customers (CustomerId, OrganizationId)
);
CREATE INDEX IX_ChurnPredictions_Ranking ON dbo.ChurnPredictions (ChurnRunId, ChurnProbability DESC) INCLUDE (RiskTier, PredictedChurn);
CREATE INDEX IX_ChurnPredictions_Customer ON dbo.ChurnPredictions (CustomerId, ChurnRunId) INCLUDE (ChurnProbability);
GO

-- Customers that were known but not scored. Show them as "not scored", never as low risk.
CREATE TABLE dbo.ChurnExclusions (
    ChurnRunId      BIGINT       NOT NULL,
    CustomerId      INT          NOT NULL,
    OrganizationId  INT          NOT NULL,
    Reason          VARCHAR(64)  NOT NULL,
    CONSTRAINT PK_ChurnExclusions PRIMARY KEY CLUSTERED (ChurnRunId, CustomerId),
    CONSTRAINT FK_ChurnExclusions_Runs FOREIGN KEY (ChurnRunId, OrganizationId) REFERENCES dbo.ChurnRuns (ChurnRunId, OrganizationId) ON DELETE CASCADE,
    CONSTRAINT FK_ChurnExclusions_Customers FOREIGN KEY (CustomerId, OrganizationId) REFERENCES dbo.Customers (CustomerId, OrganizationId)
);
GO

-- What really happened, written only after OutcomeEndDate is completely imported. No row = not known yet. Shared by reruns of the same date.
CREATE TABLE dbo.ChurnOutcomes (
    OrganizationId  INT           NOT NULL,
    CustomerId      INT           NOT NULL,
    AsOfDate        DATE          NOT NULL,
    HorizonDays     SMALLINT      NOT NULL,
    Outcome         VARCHAR(10)   NOT NULL,              -- Unknown: deleted or merged customer, or a gap in the sales data
    EvaluatedAtUtc  DATETIME2(0)  NOT NULL CONSTRAINT DF_ChurnOutcomes_Evaluated DEFAULT (SYSUTCDATETIME()),
    CONSTRAINT PK_ChurnOutcomes PRIMARY KEY CLUSTERED (OrganizationId, AsOfDate, HorizonDays, CustomerId),
    CONSTRAINT CK_ChurnOutcomes_Outcome CHECK (Outcome IN ('Churned', 'Retained', 'Unknown')),
    CONSTRAINT FK_ChurnOutcomes_Customers FOREIGN KEY (CustomerId, OrganizationId) REFERENCES dbo.Customers (CustomerId, OrganizationId)
);
GO
