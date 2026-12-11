# voiptooling for Home Assistant

A Home Assistant integration for a self-hosted **voiptooling** server, which manages a [voip.ms](https://voip.ms) account and the phone adapter (ATA) the phone plugs into. It shows the account balance, call history and address book, toggles the adapter's calling features, and adds contacts or changes the adapter's list of dialable numbers.

The integration only talks to your voiptooling server over your network. It holds no voip.ms or phone adapter credentials of its own: you give it the server's address and API token when you set it up.

## Install

1. On the voiptooling server, set `HA_API_TOKEN` (for example from `openssl rand -hex 32`) and restart it. `DEVICE_PASSWORD` (the phone adapter's admin password) must be set for the switches. For voip.ms data, also set `VOIPMS_USERNAME` and `VOIPMS_API_PASSWORD`.
2. Install the integration:
   - **HACS:** HACS → ⋮ → Custom repositories → add `https://github.com/rosnermd/voiptooling-ha` as an *Integration*, then install **voiptooling**. HACS then offers updates when a new release is published.
   - **By hand:** copy `custom_components/voiptooling` into Home Assistant's `config/custom_components/`.
3. Restart Home Assistant, then Settings → Devices & services → Add integration → **voiptooling**. Enter the server URL (`http://<server>:8080`) and the token.

Anyone holding the token can read your balance, calls and contacts, add contacts and change the phone adapter, so treat it like a password.

## Entities

| Device | Entity | What it shows |
|---|---|---|
| voip.ms account | Balance, Spent today, Calls today | From voip.ms, in Home Assistant's currency setting |
| | Last call | Contact name (else the number). Attributes: time, direction, disposition, duration, allowed, blocked |
| | Recent calls | Count of calls in the last 7 days (up to 25). The `calls` attribute lists them |
| | Allowed contacts | Count of the Allowed group. The `contacts` attribute lists name and number |
| | Address book | Count of all phonebook contacts. The `contacts` attribute lists each one, sorted by name: `id`, `name`, `number`, `group`, `note`, `speed_dial`, `allowed`, `blocked` (empty fields are left out). Not stored in history |
| | Address book (to-do list) | Every contact as an editable list: add, rename or delete items to change the address book (see below) |
| | Allowed list | To-do list of the Allowed group, one item per contact. Add an item to allow a number, delete one to disallow it |
| | Low balance | On when the balance is under the server's `LOW_BALANCE_THRESHOLD` |
| Phone adapter | Registered | The adapter's sub-account is registered with voip.ms |
| | Hide caller ID, Block anonymous calls, Do not disturb | The adapter's calling-feature toggles |

The voip.ms entities exist only when the server has voip.ms credentials. If voip.ms fails (for example its IP allow-list), they go unavailable and the switches keep working.

The integration polls once a minute. voip.ms adds a call to its history only after the call ends, so these entities are not a ringing alert.

**Anything that changes the phone adapter reboots it**: the toggles, the Allowed list, and adding a contact with `allowed: true`. A reboot drops any call in progress and takes about a minute.

## Upgrading from 0.3 or earlier

The adapter device is now called **Phone adapter**, and its maker and model come from the server's `DEVICE_MODEL`. Existing installs keep their entity IDs (for example `switch.obi110_do_not_disturb`), so automations and dashboards keep working. New installs get IDs like `switch.phone_adapter_do_not_disturb`. To rename old IDs, use the entity's settings in Home Assistant.

## Allowed list

Add the Allowed list to a dashboard with the stock To-do list card. To allow a number, add an item with the number and an optional name, such as `Dad 212-555-0163`. To disallow one, delete its item. The voip.ms Allowed group changes first, then the adapter's dial plan. If voip.ms changes but the adapter can't be updated, Home Assistant shows an error and the server's Device page can sync it later. Items can't be renamed or checked off. Anyone who can edit this list can change who the phone may call, so limit dashboard access accordingly.

## Editing the address book

Add the **Address book** to-do list (`todo.voip_ms_account_address_book`) to a dashboard with the stock To-do list card. Each contact is an item such as `Plumber (2125550100)`; its note is the item's description.

- **Add:** type a name and number, such as `Plumber 212-555-0100`. A number that is already in the address book is not added twice; you get a message naming the existing contact.
- **Edit:** open an item and change its text or description. The name and number come from the text, so keep the number in it. Caller ID override, speed dial and group are kept; change those in the voiptooling web UI.
- **Delete:** deleting an item **deletes the contact from voip.ms, with no undo**. Anyone who can edit this list can do that, so limit who can see the dashboard.
- Items can't be checked off.

Changing the number of an Allowed contact, or deleting one, also updates the phone adapter, which reboots it. Needs a server with `PUT` / `DELETE /api/ha/phonebook/<id>`; on an older server the list is unavailable or edits fail.

## Adding contacts

The **voiptooling: Add contact** action (`voiptooling.add_contact`) adds a number to the voip.ms address book:

| Field | |
|---|---|
| `name` | Contact name (required) |
| `number` | Phone number in any common format (required) |
| `note` | Optional |
| `allowed` | `true` also puts the contact in the Allowed group so the phone can dial it (reboots the phone adapter) |
| `config_entry_id` | Only needed if you set up more than one server |

If the number is already in the address book, the existing contact is kept as it is (name and note unchanged); with `allowed: true` it is still added to the Allowed group. Call the action with a response variable to get `contact`, `created` (false when the number already existed) and `deviceSync`. Example, a script that lets the phone dial the last caller:

```yaml
script:
  allow_last_caller:
    sequence:
      - action: voiptooling.add_contact
        data:
          name: "{{ state_attr('sensor.voip_ms_account_last_call', 'caller') }}"
          number: "{{ state_attr('sensor.voip_ms_account_last_call', 'callerNumber') }}"
          allowed: true
```

## Call events

The integration fires a `voiptooling_call` event for each call that appears in the history, oldest first, with the call record as event data (`date`, `contactName`, `callerId`, `callerNumber`, `direction`, `disposition`, `seconds`, `allowed`, `blocked`...). History that exists when Home Assistant starts is not replayed. Example, a missed-call notification:

```yaml
automation:
  - alias: Missed call on the home phone
    triggers:
      - trigger: event
        event_type: voiptooling_call
        event_data:
          direction: inbound
    conditions:
      - condition: template
        value_template: "{{ trigger.event.data.disposition != 'ANSWERED' }}"
    actions:
      - action: notify.notify
        data:
          message: >-
            Missed call from {{ trigger.event.data.contactName or trigger.event.data.callerId }}
```

For a ringing alert, use the voiptooling server's `PHONE_WEBHOOK_URL`: with the adapter sending syslog to the server, it POSTs `{"event": "ringing", "number": "...", "name": "..."}` once per call, which a Home Assistant webhook trigger can pick up. See the server's README.

## Server endpoints

The integration uses these endpoints on the voiptooling server. Every request needs `Authorization: Bearer <HA_API_TOKEN>`.

- `GET /api/ha/summary`: balance, phone adapter registration, recent calls, Allowed contacts, the address book and the three toggles.
- `POST /api/ha/phonebook` with `{"name": "...", "number": "...", "note": "...", "allowed": false}`: adds a contact.
- `PUT /api/ha/phonebook/<id>` with `{"name": "...", "number": "...", "note": "..."}`: edits a contact. `DELETE /api/ha/phonebook/<id>`: deletes it.
- `POST /api/ha/allowed/add` with `{"number": "...", "name": "..."}` and `POST /api/ha/allowed/remove` with `{"number": "..."}`: change the Allowed group, then the phone adapter.
- `GET` / `POST /api/ha/obi/settings/<name>` with `{"value": true}`: read or change a toggle. The path keeps its old name for every adapter.

The address book and Add contact need a server version that has `/api/ha/phonebook`; on an older server the Address book sensor shows 0 and the action fails.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

Home Assistant does not run on Windows; use Linux, macOS or WSL.

## Releases

GitHub Actions runs the tests on every pull request and push to `main`. When tests pass on `main` and the `version` in `custom_components/voiptooling/manifest.json` has no release yet, it publishes release `v<version>` with notes listing the merged pull requests. HACS then offers the update. To release, bump the version in a pull request and merge it; a merge that leaves the version alone publishes nothing.
