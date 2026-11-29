# CashUp — Voice-Enabled Stock-Taking Functional Specification

## 1. Project Overview

Extend the existing CashUp Flask web application with a stock management module that allows hospitality staff to conduct stock takes using traditional manual entry and natural voice input.

The primary objective is to allow a user to physically walk through a restaurant, bar, kitchen or storeroom and record stock quantities by speaking naturally into a mobile device.

Examples of voice commands:

- "Castle Lite, 48 bottles."
- "I've got 12 Savannas."
- "Jameson, two bottles."
- "Coke 200 mil, 36 bottles."
- "I've got three cases of Castle Lite and six loose bottles."
- "Two and a half bottles of Jameson."
- "There are 24 Heineken bottles in the fridge."

The system must convert speech into structured inventory entries, match products against the existing product catalogue, validate the information and save the entries to the database.

The feature must integrate into the existing CashUp application rather than being developed as a separate application.

---

## 2. Existing Application Architecture

The existing application uses:

- Python
- Flask
- Flask application factory
- SQLAlchemy ORM
- SQLite
- Bootstrap 5
- HTML templates
- Vanilla JavaScript

The existing application includes:

- Staff management
- Cash-up entry
- Automatic tip calculations
- Cash-up validation
- Cash-up history

The existing project structure is approximately:

    cashup/
    ├── __init__.py
    ├── models.py
    ├── routes.py
    └── templates/
        ├── base.html
        ├── staff/
        └── cashup/

    run.py
    requirements.txt

## 3. Development Requirements

Before making changes:

1. Inspect the existing application and its source code.
2. Inspect the application factory and initialization logic.
3. Inspect the SQLAlchemy models and database configuration.
4. Inspect the existing routes and their conventions.
5. Inspect the base template, navigation, Bootstrap implementation and JavaScript.
6. Inspect the dependency list.
7. Identify how the database is initialized and how existing records are stored.
8. Identify any existing authentication, session management or security functionality.
9. Identify potential conflicts with the proposed stock management functionality.

Do not rewrite or refactor existing CashUp functionality unnecessarily.

Do not replace Flask, SQLAlchemy, SQLite, Bootstrap or vanilla JavaScript.

Do not introduce React or a separate backend framework.

Preserve the existing cash-up functionality and existing database records.

Implement the stock management module in a modular fashion that integrates into the existing application.

If a proposed implementation conflicts with the current architecture, adapt the implementation to the established architecture and document the adaptation.

---

## 4. Stock Management Module

Create a dedicated Stock Management module accessible through the application's navigation.

The module must provide:

- Stock dashboard
- Product catalogue
- Add product
- Edit product
- Product aliases
- Stock take creation
- Stock-taking interface
- Manual stock entry
- Voice stock entry
- Stock take review
- Stock take history
- Stock take completion

The module must use the application's existing database infrastructure.

Suggested module structure, adapted to the actual project:

    cashup/
    ├── stock/
    │   ├── __init__.py
    │   ├── routes.py
    │   ├── models.py
    │   ├── services.py
    │   ├── validation.py
    │   ├── product_matching.py
    │   └── voice.py
    ├── templates/
    │   └── stock/
    └── static/
        └── js/
            └── stocktake_voice.js

The stock module must be logically separated from the cash-up module.

---

## 5. Product Catalogue

### 5.1 Product Management

Implement a product catalogue that allows users to add, edit, view and deactivate products.

Each product should support the following fields:

- ID
- Product name
- SKU or product code (optional)
- Category (optional)
- Base counting unit
- Active/inactive status
- Created timestamp
- Updated timestamp

Examples:

- Castle Lite 330ml
- Savanna Dry 330ml
- Jameson Irish Whiskey
- Coca-Cola 200ml
- Gordon's Gin
- Heineken 330ml

### 5.2 Product Categories

Categories should be optional and configurable or easily extendable.

Initial suggested categories:

- Beer
- Cider
- Wine
- Spirits
- Soft Drinks
- Juices
- Water
- Food
- Other

Do not make categories a hardcoded restriction preventing users from creating products.

### 5.3 Product Units

Products must support a defined base counting unit.

Examples:

- Bottle
- Can
- Unit
- Pack
- Kilogram
- Gram
- Litre
- Millilitre

The system must store quantities in a consistent base unit for each product.

The AI must not invent product units or conversions.

### 5.4 Product Aliases

Implement an alias system allowing each product to have multiple alternative names.

Examples:

Canonical product: Coca-Cola 200ml

Aliases:

- Coke
- Coca Cola
- Coke 200
- Coca-Cola 200 mil

Canonical product: Castle Lite 330ml

Aliases:

- Castle Light
- Castle Lite
- Castle

Aliases must be stored in the database and associated with products.

Users must be able to add, edit and remove aliases through the product management interface.

Aliases must be used during product matching.

Prevent duplicate aliases where practical.

Alias matching should be case-insensitive.

---

## 6. Stock Take Management

### 6.1 Create Stock Take

Users must be able to create a stock-taking session.

A stock take must contain:

- Stock take ID
- Stock take date
- Stock take name or description (optional)
- Stock take location (optional)
- Status
- Created timestamp
- Completed timestamp (optional)

Initial stock take statuses:

- Draft
- In Progress
- Completed

Users must be able to create a stock take without specifying a location.

Locations may initially be free-text values, for example:

- Main Bar
- Store Room
- Kitchen
- Beach Bar
- Wine Store

Location management may be introduced later.

### 6.2 Stock Take Workflow

The workflow must be:

1. User opens Stock Management.
2. User creates a stock take.
3. User enters date and optional location.
4. User opens the counting interface.
5. User records quantities manually or through voice.
6. Entries are displayed in a list.
7. User can review, edit or remove entries while the session is open.
8. User completes the stock take.
9. Completed stock takes are accessible through history.

A completed stock take must not be editable through ordinary entry actions.

If corrections to completed stock takes are implemented, they must be explicitly controlled and documented.

---

## 7. Stock Take Entries

Each stock take entry must contain:

- Entry ID
- Stock take ID
- Product ID
- Quantity
- Unit
- Input method
- Optional original transcription
- Created timestamp
- Updated timestamp

Input method values:

- Manual
- Voice

The stock take entry must reference a product in the database rather than storing only the interpreted product name.

### 7.1 Manual Stock Entry

Users must be able to:

- Select a product.
- Enter a quantity.
- Submit the entry.
- Edit the entry.
- Remove an entry.
- See entries recorded during the current session.

Manual entry must remain available even if voice services are unavailable.

### 7.2 Quantity Validation

The system must:

- Accept valid numeric quantities.
- Support decimal quantities where appropriate.
- Reject invalid values.
- Reject negative quantities unless an explicitly justified future inventory adjustment feature allows them.
- Validate the product and unit.
- Validate the stock take's status.
- Prevent entries into completed stock takes.

Validation must occur on the backend.

Frontend validation may supplement backend validation but must not replace it.

---

## 8. Voice Stock-Taking Interface

### 8.1 Interface Requirements

Implement a mobile-friendly stock-taking interface using Bootstrap 5 and vanilla JavaScript.

The interface must include:

- Stock take details
- Stock take status
- Product count summary
- Counted entries list
- Microphone control
- Transcription display
- Parsed entry preview where appropriate
- Product confirmation interface
- Manual entry controls
- Edit controls
- Undo or remove entry functionality
- Error messages
- Loading indicators
- Voice service status

The interface should be designed primarily for mobile devices.

Users must be able to operate the interface with minimal typing.

### 8.2 Microphone Interaction

The initial implementation should use a tap-to-record interaction.

The workflow:

1. User taps the microphone button.
2. The application requests microphone access if required.
3. The application records audio.
4. User stops recording or recording ends through an implemented recording mechanism.
5. Audio is submitted for transcription and interpretation.
6. The interpreted entry is displayed or confirmed.
7. The system resolves the product.
8. The entry is validated and saved.
9. The stock take list updates.

The interface must indicate when recording is active.

The application must handle microphone permission denial.

The application must handle unsupported browser features.

The application must handle recording failures.

The stock-taking interface must continue to support manual entry when voice functionality cannot be used.

Do not require continuous listening for the initial MVP.

---

## 9. Speech Transcription

Implement speech transcription through an abstraction that can support an external speech recognition provider.

Do not tightly couple the stock-taking module to a specific provider.

The transcription functionality must accept audio and return text.

The transcription service must be independently replaceable.

The transcription service must not be responsible for:

- Saving stock records
- Modifying product records
- Performing stock calculations
- Completing stock takes

These responsibilities belong to the application.

Document the selected transcription provider and its configuration requirements.

API keys and credentials must be stored in environment variables, not hardcoded into the application.

If no transcription provider is configured, the application must display a clear error and preserve manual stock-taking functionality.

---

## 10. AI Natural Language Interpretation

Implement an AI-powered parser that converts transcribed speech into structured stock entries.

The parser must be separated from the transcription functionality and the database write logic.

### 10.1 Supported Interpretation

The parser should extract:

- Product name
- Quantity
- Unit
- Optional location
- Optional pack or container information

It should support:

- Single-product commands
- Multiple products in one sentence
- Natural conversational phrasing
- Numerals expressed in speech
- Simple fractional quantities
- Pack quantities where configured
- Common product shorthand

Examples:

Input:

"Castle Lite, 48 bottles."

Output:

    {
      "items": [
        {
          "product_name": "Castle Lite",
          "quantity": 48,
          "unit": "bottle"
        }
      ]
    }

Input:

"Two bottles of Jameson."

Output:

    {
      "items": [
        {
          "product_name": "Jameson",
          "quantity": 2,
          "unit": "bottle"
        }
      ]
    }

Input:

"Six bottles of Gordon's and 24 Savannas."

Output:

    {
      "items": [
        {
          "product_name": "Gordon's",
          "quantity": 6,
          "unit": "bottle"
        },
        {
          "product_name": "Savanna",
          "quantity": 24,
          "unit": "bottle"
        }
      ]
    }

Input:

"Three cases of Castle Lite and six loose bottles."

The parser may interpret this as:

    {
      "items": [
        {
          "product_name": "Castle Lite",
          "quantity": 3,
          "unit": "case"
        },
        {
          "product_name": "Castle Lite",
          "quantity": 6,
          "unit": "bottle"
        }
      ]
    }

The system must then use catalogue-configured conversions to convert these quantities into the base unit.

The AI must not invent case sizes or unit conversions.

### 10.2 Structured Output

The parser must return structured data conforming to a defined schema.

Suggested structure:

    {
      "items": [
        {
          "product_name": "Castle Lite",
          "quantity": 48,
          "unit": "bottle"
        }
      ],
      "requires_clarification": false,
      "clarification_reason": null
    }

The application must validate the parser's response before using it.

The application must not blindly trust AI-generated JSON.

The parser must not have direct database write access.

### 10.3 Ambiguous Input

If the parser cannot confidently determine the product, quantity or unit, it must flag the entry for clarification.

The parser must not silently invent missing quantities or product names.

Examples:

- "Coke, 30" when multiple Coke products exist.
- "Two crates" without a product.
- "About a dozen" where interpretation is uncertain.
- A product name that does not exist in the catalogue.

The application should display an appropriate clarification prompt.

---

## 11. Product Matching

Implement a product-matching service.

The matching process should follow this priority:

1. Exact canonical product name.
2. Exact alias match.
3. Normalised name match.
4. Fuzzy text matching.
5. AI-assisted product resolution, if needed.
6. User confirmation.

The product matching service must return:

- Matched product ID, where available.
- Matched product name.
- Match method.
- Confidence or match status.
- Candidate products where applicable.

The system must not silently select a product where multiple plausible products exist.

### 11.1 Product Confirmation

When a product cannot be reliably matched, display the possible matches to the user.

Example:

User says:

"Coke, 24."

Catalogue contains:

- Coca-Cola 200ml
- Coca-Cola 330ml
- Coca-Cola 1L

The system must prompt the user to select the correct product.

After confirmation, the entry may be saved.

If a product cannot be matched, the user must be able to:

- Select an existing product manually.
- Cancel the entry.

Product creation during stock-taking may be considered a future enhancement rather than mandatory for the MVP.

---

## 12. Unit Conversion

Implement a controlled unit conversion mechanism.

Examples:

- 1 case = 24 bottles
- 1 crate = 12 bottles
- 1 litre = 1000 millilitres

Conversions must be defined by the product or by an appropriate configurable conversion mechanism.

The system must never rely on the AI to determine pack sizes.

The system must validate conversions.

The application must convert quantities into the product's base counting unit before storing the final count.

The conversion implementation should support future extension to additional units and pack types.

For the initial MVP, implement only the conversion functionality required by the actual catalogue and stock-taking workflows.

---

## 13. Stock Entry Processing

Implement a backend service responsible for processing stock entries.

Suggested function:

    add_stock_entry(
        stock_take_id,
        product_id,
        quantity,
        unit,
        input_method,
        transcription=None
    )

The function must:

1. Validate the stock take.
2. Confirm the stock take is not completed.
3. Validate the product.
4. Validate the quantity.
5. Validate the unit.
6. Apply configured unit conversion.
7. Create the stock entry.
8. Commit the database transaction.
9. Return a structured result.

The function must not depend on AI functionality.

The same function should be used by both manual and voice stock entry.

This ensures that manual and AI-generated entries follow identical business rules.

---

## 14. Entry Correction and Undo

Users must be able to edit or remove stock entries during an active stock take.

The interface should support:

- Undoing the most recent entry.
- Removing a selected entry.
- Editing an incorrect quantity.
- Correcting a product selection.

Corrections must not result in accidental duplicate entries.

Entry operations must validate the stock take's status.

Completed stock takes must not permit ordinary editing.

The implementation should preserve appropriate audit information where practical.

---

## 15. Duplicate Detection

The system should detect potential duplicate product entries during an active stock take.

If the same product is counted more than once, the system must warn the user.

The system should not automatically discard an entry.

The user must be able to:

- Add the new quantity to the existing entry.
- Keep entries separate.
- Correct an existing entry.

The initial implementation may consolidate multiple counts of the same product into a single total, provided the user is informed and the behaviour is consistent.

Duplicate detection must not incorrectly prevent legitimate repeated counting.

---

## 16. Stock Take Review and Completion

Before completing a stock take, users must be able to review all entries.

The review screen must display:

- Product name
- Quantity
- Unit
- Entry method
- Entry timestamp, where appropriate

Users must be able to correct entries before completing the session.

Completing a stock take must change its status to Completed and record the completion timestamp.

Completed stock takes must be accessible from the history interface.

Stock take completion must be handled by the backend.

The system must not allow completion of an invalid stock take.

---

## 17. Stock Take History

Implement a history interface that allows users to view previous stock takes.

The history screen should support filtering by:

- Date
- Location, where available
- Status

Each stock take should be accessible for viewing.

Completed stock takes should be viewable without allowing ordinary modification.

The interface should display:

- Date
- Location
- Status
- Number of products counted
- Completion status

---

## 18. Dashboard

Create a basic stock dashboard.

The initial dashboard should provide:

- Create new stock take
- View stock take history
- View product catalogue
- Count of products in the catalogue
- Recent stock takes

Do not implement advanced analytics or forecasting in the MVP.

---

## 19. Proposed Routes

Adapt these routes to the application's existing routing conventions.

### Pages

    GET /stock/
    GET /stock/products
    GET /stock/products/add
    POST /stock/products/add
    GET /stock/products/<product_id>/edit
    POST /stock/products/<product_id>/edit
    GET /stock/takes/new
    POST /stock/takes/new
    GET /stock/takes/<stock_take_id>
    GET /stock/takes/<stock_take_id>/count
    GET /stock/takes/history
    POST /stock/takes/<stock_take_id>/complete

### API

    POST /stock/api/voice/parse
    POST /stock/api/entries
    PUT /stock/api/entries/<entry_id>
    DELETE /stock/api/entries/<entry_id>

The voice parse endpoint should accept audio input, process transcription and interpretation and return structured results for confirmation and entry processing.

The entry endpoint must accept validated structured data and use the stock entry processing service.

The voice parse endpoint must not directly save inventory entries unless the application has an explicitly implemented confirmation mechanism.

Adapt endpoint names and payload structures as necessary to the existing application.

---

## 20. Suggested API Response

Successful parsing:

    {
      "success": true,
      "items": [
        {
          "product_name": "Castle Lite",
          "quantity": 48,
          "unit": "bottle",
          "matched_product_id": 12,
          "matched_product_name": "Castle Lite 330ml",
          "match_status": "matched"
        }
      ],
      "requires_confirmation": false,
      "message": null
    }

Ambiguous match:

    {
      "success": true,
      "items": [
        {
          "product_name": "Coke",
          "quantity": 24,
          "unit": "bottle",
          "match_status": "ambiguous",
          "candidates": [
            {
              "id": 1,
              "name": "Coca-Cola 200ml"
            },
            {
              "id": 2,
              "name": "Coca-Cola 330ml"
            }
          ]
        }
      ],
      "requires_confirmation": true,
      "message": "Please select the correct product."
    }

Error:

    {
      "success": false,
      "items": [],
      "message": "Unable to process audio. Please try again or enter the stock manually."
    }

These are examples. Actual response structures should be consistent across endpoints and appropriate to the existing application.

---

## 21. Database Requirements

Implement new SQLAlchemy models without disrupting the existing Staff and CashUp models.

Proposed models:

### Product

- id
- name
- sku
- category
- base_unit
- active
- created_at
- updated_at

### ProductAlias

- id
- product_id
- alias
- created_at

### StockTake

- id
- date
- name
- location
- status
- created_at
- completed_at

### StockTakeEntry

- id
- stock_take_id
- product_id
- quantity
- unit
- input_method
- transcription
- created_at
- updated_at

### ProductConversion

If needed to support pack sizes:

- id
- product_id
- source_unit
- conversion_factor
- base_unit

Example:

- Product: Castle Lite 330ml
- Source unit: Case
- Conversion factor: 24
- Base unit: Bottle

Use appropriate SQLAlchemy relationships, constraints and indexes.

Ensure database initialization or migration is compatible with the existing application.

Do not delete or recreate the existing database.

If a migration strategy is required, implement or document it before making schema changes.

---

## 22. AI Provider Configuration

AI and speech services must be configurable through environment variables.

Do not hardcode API keys.

Implement a provider abstraction so the application can use an external speech-to-text and language-model provider without embedding provider-specific logic throughout the stock module.

Document:

- Required API keys.
- Environment variables.
- Provider configuration.
- Dependencies.
- How to disable voice functionality.
- How to test the voice functionality.

The application must remain usable without AI credentials.

Manual stock-taking must always be available.

---

## 23. Security and Reliability

Implement the following safeguards:

- Backend validation of all stock entries.
- Validation of stock take status.
- Validation of product IDs.
- Validation of units.
- Validation of quantities.
- Safe handling of audio uploads.
- Audio file size limits.
- Audio file type validation.
- API key protection.
- Appropriate handling of AI service failures.
- Database transaction handling.
- Appropriate error messages.
- No blind AI database writes.
- No duplicate submissions caused by repeated frontend requests.
- No ordinary modification of completed stock takes.

Use existing security patterns where available.

Do not introduce unnecessary infrastructure.

---

## 24. User Interface Design

Use the existing Bootstrap 5 design language.

The stock-taking interface should be mobile-first.

The interface must be practical for hospitality employees working in:

- Bars
- Restaurants
- Kitchens
- Storerooms
- Beverage storage areas

Avoid unnecessary visual complexity.

The microphone control should be easy to access.

The stock count list should be easy to read.

The interface should clearly distinguish:

- Recording
- Transcribing
- Processing
- Product matching
- Confirmation required
- Entry saved
- Error

Provide clear feedback for every action.

The interface should not require users to reload the entire page after every successful voice entry if a lightweight JavaScript update can accomplish this.

Use vanilla JavaScript and existing Bootstrap conventions.

---

## 25. Testing Requirements

Implement appropriate tests or a documented test plan for:

### Product catalogue

- Create product.
- Edit product.
- Deactivate product.
- Create alias.
- Match alias.

### Stock takes

- Create stock take.
- Add entry.
- Edit entry.
- Remove entry.
- Complete stock take.
- Reject entries into completed stock takes.

### Validation

- Valid quantities.
- Invalid quantities.
- Negative quantities.
- Invalid products.
- Invalid units.
- Invalid stock take IDs.

### Voice

- Valid transcription.
- Parser response.
- Multiple product interpretation.
- Invalid AI response.
- Unmatched product.
- Ambiguous product.
- Service unavailable.

### Unit conversion

- Valid conversion.
- Invalid unit.
- Missing conversion.
- Conversion result.

### Reliability

- Manual entry works without AI configuration.
- AI failure does not break stock-taking.
- Repeated submissions do not create unintended duplicate records.
- Existing cash-up functionality continues working.

---

## 26. Implementation Sequence

Implement the project incrementally.

### Phase 1 — Foundation

- Inspect existing architecture.
- Implement stock models.
- Integrate database initialization.
- Create stock blueprint or module.
- Integrate navigation.

### Phase 2 — Catalogue

- Product list.
- Product creation.
- Product editing.
- Product deactivation.
- Alias management.
- Base unit management.

### Phase 3 — Manual stock-taking

- Stock take creation.
- Stock count interface.
- Manual entry.
- Edit and remove entries.
- Validation.
- Stock take history.
- Stock take completion.

### Phase 4 — Voice infrastructure

- Audio capture.
- Microphone interaction.
- Transcription integration.
- Provider configuration.
- Error handling.

### Phase 5 — AI interpretation

- Structured parsing.
- Multiple product extraction.
- Quantity extraction.
- Unit extraction.
- Clarification handling.

### Phase 6 — Product matching

- Exact matching.
- Alias matching.
- Normalisation.
- Fuzzy matching.
- Ambiguity handling.
- Confirmation UI.

### Phase 7 — Conversion and refinement

- Product conversions.
- Pack conversion.
- Duplicate warnings.
- Undo and correction.

### Phase 8 — Testing and hardening

- Backend tests.
- Frontend testing.
- Mobile testing.
- AI failure testing.
- Regression testing of CashUp.

Do not attempt to implement all phases in one large change.

---

## 27. Cursor Implementation Instructions

Treat this specification as the functional requirements document for the stock management extension.

Before implementation, inspect the existing codebase and determine how the specification fits the current application.

Then:

1. Provide a brief implementation plan based on the actual code.
2. Identify existing files that will be modified.
3. Identify new files that will be created.
4. Identify database changes.
5. Identify any dependencies that must be added.
6. Identify any architectural adjustments required.

Implement in incremental phases.

After each phase:

- Explain what was implemented.
- Identify the files changed.
- Run available tests.
- Verify that existing CashUp functionality remains intact.
- Identify outstanding issues before proceeding.

Do not rewrite unrelated functionality.

Do not introduce unnecessary abstractions or dependencies.

Do not implement features outside the scope of this specification without first explaining why they are required.

Prioritise maintainability, reliability, straightforward implementation and usability in real hospitality environments.

The completed MVP must allow a user to create a stock take, manually count stock, record stock through voice, resolve products, validate quantities, save entries, review counts and complete a stock take.

Voice input must be an additional method of recording inventory, not a replacement for manual stock entry.