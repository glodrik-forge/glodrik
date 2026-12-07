# Glodrik Release Notes

**Topics**

- <a href="#v0-1-0rc1">v0\.1\.0rc1</a>
    - <a href="#minor-changes">Minor Changes</a>
- <a href="#v0-1-0a2">v0\.1\.0a2</a>
- <a href="#v0-1-0a1">v0\.1\.0a1</a>
    - <a href="#release-summary">Release Summary</a>

<a id="v0-1-0rc1"></a>
## v0\.1\.0rc1

<a id="minor-changes"></a>
### Minor Changes

* API \- <code>GLODRIK\_API\_NAME</code> sets the API\'s name in the topology \(default the hostname\)\.
* Demo data\, to see how Glodrik is set up \- <code>python \-m glodrik\_api demo\-data</code> creates a credential\, a project\, an inventory and two templates\, one of them with a survey whose questions depend on earlier answers\; <code>\-\-remove</code> deletes them again\.
* GitHub now offers issue forms for bug reports\, feature requests\, questions\, and feedback\.
* The <code>glodrik\.report</code> collection moved to a repository of its own\, github\.com/glodrik\-forge/ansible\-collection\-glodrik\.report\. The API image serves the version it pins\, as before at <code>/api/external/collection</code>\; <code>GLODRIK\_COLLECTION\_DIR</code> has no default anymore\.

<a id="v0-1-0a2"></a>
## v0\.1\.0a2

<a id="v0-1-0a1"></a>
## v0\.1\.0a1

<a id="release-summary"></a>
### Release Summary

The first release of Glodrik\.
